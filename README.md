# bitcoin-chainstate-from-scratch

An educational, from-scratch implementation of the core of Bitcoin's chain state in pure Python
(standard library only): parsing transactions and blocks, proof-of-work arithmetic, merkle trees,
and a UTXO set that applies and rolls back blocks. Its output is checked end-to-end against
Bitcoin Core on a regtest chain.

> **This is a learning project, not a node.** It does not verify scripts or signatures, does not talk
> to the P2P network and keeps everything in memory. Do not use it for real funds or as a source of truth.

## What is implemented

| Area | Module | What it does |
|---|---|---|
| Transactions | `src/tx_class.py` | Parse legacy and SegWit transactions (marker/flag, witness stacks); serialize without witness; `txid` |
| Scripts / addresses | `src/tx_class.py` | Classify P2PK / P2PKH `scriptPubKey`; hash160 ↔ P2PKH address (Base58Check with checksum) |
| Block headers | `src/block_class.py` | Parse/serialize the 80-byte header, block hash, `bits` ↔ target, difficulty, PoW check, difficulty retarget |
| Merkle trees | `src/block_class.py` | Merkle root (odd-level duplication), merkle proofs and their verification |
| Full blocks | `src/full_block.py` | Raw block → header + list of transactions |
| UTXO set | `src/utxo.py` | Apply a transaction / block and return undo data; roll a block back |
| Chain state | `src/utxo.py` | `ChainState`: UTXO set + chain tip + height + undo data for the last 288 blocks |

Consensus rules enforced when a block is applied:

- exactly one coinbase, and it is the first transaction;
- coinbase outputs mature after 100 blocks;
- inputs must exist and must not be spent twice, including within the same block;
- outputs created earlier in the same block can be spent later in it;
- sum of inputs ≥ sum of outputs; the fee goes to the miner;
- coinbase amount ≤ block subsidy (with halvings) + fees;
- an output that already exists cannot be created again (in the spirit of BIP30);
- `OP_RETURN` outputs are unspendable and are not stored;
- when a block is connected, its `prev_block_hash` must be the current tip and its merkle root must
  match its transactions; only the tip can be disconnected.

## What is NOT implemented

- script and signature validation (behaves as if every script were valid, similar to `assumevalid`);
- PoW and difficulty checks when connecting a block (the functions exist in `block_class.py`
  but `ChainState.connect` does not call them); median-time-past and timestamp rules;
- block weight/size, sigops, BIP34 (height in coinbase), BIP68/112/113, locktime,
  the BIP141 witness commitment, the `MAX_MONEY` range check;
- P2P networking, mempool, chain selection / automatic reorgs (only manual `disconnect`);
- persistence: the UTXO set is a Python `dict` in RAM. That is enough for regtest; mainnet
  (~180M UTXOs) would need a key-value store such as LevelDB.

## Verification

**Unit tests**: 425 `pytest` tests. They include real mainnet data: the transactions of block 100025
and the 2 736 txids of block 974676 for the merkle root. Each value is checked against a block explorer.

```bash
pip install pytest
pytest -q tests
```

**End-to-end against Bitcoin Core 32.1 (regtest).** `tools/build_regtest_chain.py` builds a 160-block chain
with Core's wallet. It covers coinbase maturity, P2PKH and P2WPKH outputs, transactions with many inputs and many
outputs, a child spending its unconfirmed parent in the same block, an `OP_RETURN` output and the regtest halving at
height 150 followed by a coinbase that collects fees. `tools/verify_against_core.py` replays every block
through this code and compares:

- every block hash, merkle root and txid with Core;
- the resulting UTXO set with `gettxoutsetinfo` (tip, height, count, total amount)
  and every entry with `gettxout` (amount, `scriptPubKey`, coinbase flag);
- disconnecting every block, which must return to genesis with an empty set.

Result:

```
[blocks] 161 blocks, 167 tx, mismatching blocks: 0
[utxo]   height 160 vs 160 | entries 165 vs 165 | total 772500000000 vs 772500000000 sat | mismatching entries: 0
[undo]   after disconnecting all: height 0, entries 0, tip is genesis: True
RESULT: OK, matches Bitcoin Core
```

The check is not vacuous: with a deliberately broken copy that stores `OP_RETURN` outputs, it reports
`FAIL ['count', 'entries']`.

To reproduce, install [Bitcoin Core](https://bitcoincore.org/en/download/) (32.x), then:

```bash
mkdir -p /tmp/regtest && cat > /tmp/regtest/bitcoin.conf <<'EOF'
regtest=1
[regtest]
listen=0
fallbackfee=0.0001
txindex=1
EOF
bitcoind -datadir=/tmp/regtest -daemon

export BITCOIN_DATADIR=/tmp/regtest   # BITCOIN_CLI=/path/to/bitcoin-cli if it is not in PATH
python tools/build_regtest_chain.py    # needs a fresh datadir (height 0)
python tools/verify_against_core.py    # exit code 0 = everything matches

bitcoin-cli -datadir=/tmp/regtest stop
```

## Layout

```
src/     implementation
tests/   unit tests; tests/data/ holds real mainnet blocks/transactions used by them
tools/   regtest chain builder and end-to-end verification against Bitcoin Core
docs/    study notes with sources (BIPs, Bitcoin Core code, references) for each topic
```

Requires Python 3.11+.

## Authorship

The implementation in `src/` was written by me while learning how Bitcoin works.
Tests and regtest tools in `tools/` were written with the help of
an AI assistant (Claude, model Opus 5.5).

## License

MIT, see [LICENSE](LICENSE).
