"""Build a small regtest chain (genesis + 160 blocks) that exercises the rules this code implements.

Covers: coinbase maturity (spends start once 10 coinbases have matured), legacy P2PKH and SegWit P2WPKH outputs,
transactions with many inputs and many outputs, a child spending its unconfirmed parent in the same block,
an OP_RETURN output, the regtest halving at height 150 and fees collected by a coinbase after it.

Run against an EMPTY regtest datadir with a running bitcoind (see README).
"""
from core_cli import cli, cli_json

W = "lab"


def mine(n: int) -> None:
    cli("generatetoaddress", n, cli("getnewaddress", "", "legacy", wallet=W))


def main() -> None:
    if int(cli("getblockcount")) != 0:
        raise SystemExit("node must be at height 0 (fresh regtest datadir)")
    if W not in cli_json("listwallets"):
        cli("createwallet", W)

    mine(110)  # 10 coinbases (500 BTC) become spendable

    legacy = [cli("getnewaddress", "", "legacy", wallet=W) for _ in range(3)]
    segwit = [cli("getnewaddress", "", "bech32", wallet=W) for _ in range(2)]

    # block 111: many outputs; many inputs; OP_RETURN
    cli("sendmany", "", '{"%s": 1, "%s": 2, "%s": 3, "%s": 4}' % (legacy[0], legacy[1], segwit[0], segwit[1]), wallet=W)
    cli("sendtoaddress", legacy[2], 120, wallet=W)  # > 2 coinbases of 50 BTC -> several inputs
    cli("send", '[{"%s": 0.5}, {"data": "6c6162"}]' % segwit[0], wallet=W)

    # child of an unconfirmed P2WPKH parent, mined in the same block as the parent
    parent = cli("sendtoaddress", segwit[1], 7, wallet=W)
    vout = next(o["n"] for o in cli_json("getrawtransaction", parent, 1)["vout"]
                if o["scriptPubKey"].get("address") == segwit[1])
    child_addr = cli("getnewaddress", "", "legacy", wallet=W)
    cli("send", '[{"%s": 6.9}]' % child_addr, "null", "unset", "null",
        '{"inputs": [{"txid": "%s", "vout": %d}], "add_inputs": false, "change_address": "%s"}'
        % (parent, vout, segwit[1]), wallet=W)
    mine(1)

    mine(152 - 111)  # through the halving at 150
    cli("sendtoaddress", legacy[0], 30, wallet=W)  # fee goes into the 25 BTC coinbase of block 153
    mine(1)
    mine(160 - 153)

    info = cli_json("gettxoutsetinfo", "none")
    print(f"height {info['height']}, txouts {info['txouts']}, total {info['total_amount']} BTC")


if __name__ == "__main__":
    main()
