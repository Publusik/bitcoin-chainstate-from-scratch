import json
from pathlib import Path

import pytest

from block_class import Block, sha256d, display
from tx_class import Transaction
from full_block import parse_full_block, full_block_from_hex

SANDBOX = Path(__file__).resolve().parent / "data"
_B = json.loads((SANDBOX / "merkle_small_block.json").read_text())
HEADER_100025 = bytes.fromhex(_B["header_raw_hex"])
HASH_100025 = _B["hash_display"]                                     # [explorer]
_T = json.loads((SANDBOX / "tx_100025.json").read_text())["txs"]
RAWS = [bytes.fromhex(t["raw_hex"]) for t in _T]                     # 5 legacy tx
TXIDS = [t["txid_display"] for t in _T]                              # [explorer]

# coinbase of block 1 of our regtest (SegWit: witness at the end, before locktime)
SEGWIT_CB = bytes.fromhex(
    "020000000001010000000000000000000000000000000000000000000000000000000000000000"
    "ffffffff025100feffffff0200f2052a010000001976a9144317c364ca3ceb526125e68ec28886"
    "079552ee6e88ac0000000000000000266a24aa21a9ede2f61c3f71d1defd3fa999dfa36953755c"
    "690689799962b48bebd836974e8cf90120000000000000000000000000000000000000000000000"
    "000000000000000000000000000"
)
SEGWIT_CB_TXID = "d4e3bf4b87945f308e100a94cd00a7c6b00c874a6d723b2443e34b13a86b67e6"


def cs(n: int) -> bytes:
    # compact size (independent of uncompact_size)
    if n < 253:
        return bytes([n])
    if n <= 0xffff:
        return b"\xfd" + n.to_bytes(2, "little")
    if n <= 0xffffffff:
        return b"\xfe" + n.to_bytes(4, "little")
    return b"\xff" + n.to_bytes(8, "little")


def block_bytes(txs: list[bytes], header: bytes = HEADER_100025, n=None) -> bytes:
    return header + cs(len(txs) if n is None else n) + b"".join(txs)


def tiny_tx(k: int) -> bytes:
    # synthetic legacy tx, k makes them all distinct
    return Transaction(version=1, tx_ins=[[sha256d(bytes([k % 256, k // 256])), 0, b"", 0xffffffff]],
                       tx_outs=[[k, b"\x51"]], locktime=0).serialize()


# ================= parse_from: one tx from a position =================

def test_parse_from_two_in_a_row_pointer_after_each():
    raw = RAWS[0] + RAWS[1]
    p = [0]
    a = Transaction.parse_from(raw, p)
    assert p[0] == len(RAWS[0])
    b = Transaction.parse_from(raw, p)
    assert p[0] == len(raw)
    assert (a.serialize(), b.serialize()) == (RAWS[0], RAWS[1])


def test_parse_from_segwit_then_legacy():
    # the end of a SegWit tx is found only via the witness → the next tx is read from the right place
    raw = SEGWIT_CB + RAWS[2]
    p = [0]
    a = Transaction.parse_from(raw, p)
    assert p[0] == len(SEGWIT_CB)
    b = Transaction.parse_from(raw, p)
    assert p[0] == len(raw)
    assert display(a.txid) == SEGWIT_CB_TXID
    assert display(b.txid) == TXIDS[2]


def test_parse_from_starts_at_given_offset():
    junk = b"\xaa" * 7
    p = [len(junk)]
    tx = Transaction.parse_from(junk + RAWS[3], p)
    assert p[0] == len(junk) + len(RAWS[3])
    assert tx.serialize() == RAWS[3]


def test_parse_from_does_not_check_end_but_parse_does():
    raw = RAWS[0] + b"\x00"
    p = [0]
    Transaction.parse_from(raw, p)            # does not raise
    assert p[0] == len(RAWS[0])               # tail was not consumed
    with pytest.raises(ValueError):
        Transaction.parse(raw)


def test_parse_from_truncated_raises():
    with pytest.raises(ValueError):
        Transaction.parse_from(RAWS[0][:-1], [0])


# ================= parse_full_block: real block 100025 =================

def test_real_block_100025_header_and_txids():
    header, txs = parse_full_block(block_bytes(RAWS))
    assert isinstance(header, Block)
    assert display(header.hash()) == HASH_100025
    assert [display(t.txid) for t in txs] == TXIDS


def test_real_block_100025_merkle_root_matches():
    header, txs = parse_full_block(block_bytes(RAWS))
    assert header.merkle_root_matches([t.txid for t in txs])


def test_real_block_100025_round_trip_each_tx():
    _, txs = parse_full_block(block_bytes(RAWS))
    assert [t.serialize() for t in txs] == RAWS


def test_merkle_detects_swapped_txs():
    # tx order in a block matters: swapped → merkle root does not match
    swapped = [RAWS[0], RAWS[2], RAWS[1], RAWS[3], RAWS[4]]
    header, txs = parse_full_block(block_bytes(swapped))
    assert not header.merkle_root_matches([t.txid for t in txs])


def test_from_hex_same_as_bytes():
    raw = block_bytes(RAWS)
    h1, t1 = parse_full_block(raw)
    h2, t2 = full_block_from_hex(raw.hex())
    assert h1.serialize() == h2.serialize()
    assert [t.txid for t in t1] == [t.txid for t in t2]


def test_returns_list_of_transactions():
    _, txs = parse_full_block(block_bytes(RAWS))
    assert type(txs) is list and len(txs) == 5
    assert all(isinstance(t, Transaction) for t in txs)


# ================= boundaries =================

def test_segwit_tx_inside_block():
    _, txs = parse_full_block(block_bytes([SEGWIT_CB, RAWS[1]]))
    assert display(txs[0].txid) == SEGWIT_CB_TXID
    assert display(txs[1].txid) == TXIDS[1]


def test_zero_txs_parses_to_empty_list():
    # the format allows N_tx=0; rejecting such a block is apply_block's job, not the parser's
    header, txs = parse_full_block(block_bytes([]))
    assert txs == []
    assert display(header.hash()) == HASH_100025


@pytest.mark.parametrize("n", [253, 300])
def test_n_tx_three_byte_compact_size(n):
    # N_tx ≥ 253 → 0xfd + 2 bytes; the first tx starts at 80+3
    txs_raw = [tiny_tx(k) for k in range(n)]
    _, txs = parse_full_block(block_bytes(txs_raw))
    assert len(txs) == n
    assert [t.serialize() for t in txs] == txs_raw


def test_trailing_byte_after_last_tx_raises():
    with pytest.raises(ValueError):
        parse_full_block(block_bytes(RAWS) + b"\x00")


def test_n_tx_larger_than_present_raises():
    with pytest.raises(ValueError):
        parse_full_block(block_bytes(RAWS, n=6))


def test_n_tx_smaller_than_present_raises():
    # extra tx at the end = trailing data → do not silently ignore
    with pytest.raises(ValueError):
        parse_full_block(block_bytes(RAWS, n=4))


def test_truncated_last_tx_raises():
    with pytest.raises(ValueError):
        parse_full_block(block_bytes(RAWS)[:-1])


def test_short_header_raises():
    with pytest.raises(ValueError):
        parse_full_block(HEADER_100025[:79])


def test_header_only_no_n_tx_raises():
    with pytest.raises(ValueError):
        parse_full_block(HEADER_100025)
