"""Replay every block of a regtest node through this code and compare the result with Bitcoin Core.

1. Each block: our block hash, merkle root, number of tx and every txid == Core.
2. ChainState.connect for blocks 1..tip: our tip, height, UTXO count, total amount == gettxoutsetinfo,
   and every one of our UTXO entries == gettxout (amount, scriptPubKey, coinbase flag).
3. ChainState.disconnect back to genesis: empty table.
Exit code 0 only if everything matches.
"""
import sys

from core_cli import cli, cli_json
from block_class import display
from full_block import full_block_from_hex
from utxo import ChainState, REGTEST_GENESIS, REG_TEST_HALVING


def main() -> int:
    tip_height = int(cli("getblockcount"))
    cs = ChainState(REGTEST_GENESIS, REG_TEST_HALVING)
    headers, bad_blocks, n_tx = [], 0, 0

    for h in range(tip_height + 1):
        bh = cli("getblockhash", h)
        info = cli_json("getblock", bh, 1)
        header, txs = full_block_from_hex(cli("getblock", bh, 0))
        n_tx += len(txs)
        if not (display(header.hash()) == bh and header.merkle_root_matches([t.txid for t in txs])
                and [display(t.txid) for t in txs] == info["tx"]):
            bad_blocks += 1
            print("block mismatch", h, bh)
        if h > 0:  # genesis coinbase is not spendable and is not in Core's UTXO set
            cs.connect(header, txs)
            headers.append(header)
    print(f"[blocks] {tip_height + 1} blocks, {n_tx} tx, mismatching blocks: {bad_blocks}")

    core = cli_json("gettxoutsetinfo", "none")
    ours_total = sum(v[0] for v in cs.utxo.values())
    core_total = round(core["total_amount"] * 100_000_000)
    bad_entries = 0
    for (txid, vout), (amount, spk, _height, is_cb) in cs.utxo.items():
        raw = cli("gettxout", display(txid), vout, "false")  # confirmed state only, ignore mempool
        r = cli_json("gettxout", display(txid), vout, "false") if raw else None
        if (r is None or round(r["value"] * 100_000_000) != amount
                or bytes.fromhex(r["scriptPubKey"]["hex"]) != spk or r["coinbase"] != bool(is_cb)):
            bad_entries += 1
            print("utxo mismatch", display(txid), vout)
    checks = {
        "tip": display(cs.tip) == core["bestblock"],
        "height": cs.height == core["height"],
        "count": len(cs.utxo) == core["txouts"],
        "total": ours_total == core_total,
        "entries": bad_entries == 0,
    }
    print(f"[utxo]   height {cs.height} vs {core['height']} | entries {len(cs.utxo)} vs {core['txouts']} | "
          f"total {ours_total} vs {core_total} sat | mismatching entries: {bad_entries}")

    for header in reversed(headers):
        cs.disconnect(header)
    checks["rollback"] = cs.tip == REGTEST_GENESIS and cs.height == 0 and len(cs.utxo) == 0
    print(f"[undo]   after disconnecting all: height {cs.height}, entries {len(cs.utxo)}, "
          f"tip is genesis: {cs.tip == REGTEST_GENESIS}")

    ok = bad_blocks == 0 and all(checks.values())
    print("RESULT:", "OK, matches Bitcoin Core" if ok else f"FAIL {[k for k, v in checks.items() if not v]}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
