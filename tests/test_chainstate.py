"""ChainState tests: utxo + tip + height change only together.

connect(header, txs): prev == tip, merkle root matches, apply_block at height+1 → tip = hash, height+1.
disconnect(header): hash == tip, undo present → disconnect_block → tip = prev, height−1, undo[hash] removed.
Undo store: {hash: diff}, no longer than diff_block_length, the oldest entry is evicted.
Any rejection → state (utxo, tip, height, undo) is unchanged.
"""
import copy

import pytest

from block_class import Block, calculate_merkle_root, display
from tx_class import Transaction
from utxo import (ChainState, MAINNET_GENESIS, REGTEST_GENESIS, REAL_HALVING,
                  REG_TEST_HALVING)

FF4 = 0xffffffff
ZERO32 = bytes(32)
SPK = b"\x76\xa9\x14" + bytes(20) + b"\x88\xac"
COIN = 100_000_000
BITS = b"\xff\xff\x7f\x20"                    # regtest; PoW is not checked here
G = bytes(range(32))                          # synthetic genesis


def cb(height, amount=50 * COIN, salt=b""):
    return Transaction(1, [[ZERO32, FF4, b"\x03" + height.to_bytes(3, "little") + salt, FF4]],
                       [[amount, SPK]], 0)


def spend(outpoints, amounts):
    return Transaction(1, [[t, v, b"", FF4] for t, v in outpoints], [[a, SPK] for a in amounts], 0)


def header(prev, txs, nonce=0):
    return Block(1, prev, calculate_merkle_root([t.txid for t in txs]), 0, BITS, nonce)


def snapshot(cs):
    return copy.deepcopy(cs.utxo), cs.tip, cs.height, copy.deepcopy(cs.undo)


def build(cs, n, start_prev=None):
    """n coinbase-only blocks on top of the current tip → [(header, txs, diff)]."""
    out = []
    for _ in range(n):
        txs = [cb(cs.height + 1)]
        h = header(cs.tip, txs)
        out.append((h, txs, cs.connect(h, txs)))
    return out


# ================= constructor =================

def test_defaults_mainnet():
    cs = ChainState()
    assert display(cs.tip) == "000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f"
    assert cs.height == 0 and cs.utxo == {} and cs.halving_interval == REAL_HALVING


def test_regtest_genesis_constant_raw_order():
    assert display(REGTEST_GENESIS) == "0f9188f13cb7b2c71f2a335e3a4fc328bf5beb436012afca590b1a11466e2206"
    assert MAINNET_GENESIS[-4:] == bytes(4)   # raw order: zeros at the END


def test_two_states_do_not_share_table():
    a, b = ChainState(G), ChainState(G)
    build(a, 1)
    assert b.utxo == {} and b.tip == G and b.height == 0 and b.undo == {}


# ================= connect =================

def test_connect_moves_tip_and_height():
    cs = ChainState(G)
    txs = [cb(1)]
    h = header(G, txs)
    diff = cs.connect(h, txs)
    assert cs.tip == h.hash() and cs.height == 1
    assert cs.utxo == {(txs[0].txid, 0): (50 * COIN, SPK, 1, 1)}
    assert diff == {(txs[0].txid, 0): None}


def test_heights_come_from_state():
    cs = ChainState(G)
    blocks = build(cs, 3)
    assert cs.height == 3
    assert sorted(v[2] for v in cs.utxo.values()) == [1, 2, 3]
    assert cs.tip == blocks[-1][0].hash()


def test_fork_second_child_of_same_parent_rejected():
    # 102a and 102b share one parent, both coinbase-only → without a tip check both would pass
    cs = ChainState(G)
    build(cs, 1)
    parent = cs.tip
    a = [cb(2, salt=b"A")]
    b = [cb(2, salt=b"B")]
    cs.connect(header(parent, a), a)
    before = snapshot(cs)
    with pytest.raises(ValueError):
        cs.connect(header(parent, b), b)
    assert snapshot(cs) == before


def test_unknown_prev_rejected():
    cs = ChainState(G)
    txs = [cb(1)]
    with pytest.raises(ValueError):
        cs.connect(header(b"\x11" * 32, txs), txs)
    assert snapshot(cs) == ({}, G, 0, {})


def test_same_block_twice_rejected_by_tip():
    cs = ChainState(G)
    txs = [cb(1)]
    h = header(G, txs)
    cs.connect(h, txs)
    before = snapshot(cs)
    with pytest.raises(ValueError):
        cs.connect(h, txs)
    assert snapshot(cs) == before


def test_merkle_mismatch_rejected():
    cs = ChainState(G)
    real = [cb(1)]
    fake = [cb(1, amount=49 * COIN)]
    with pytest.raises(ValueError):
        cs.connect(header(G, real), fake)        # real header + substituted txs
    assert snapshot(cs) == ({}, G, 0, {})


def test_tx_order_matters_for_merkle():
    cs = ChainState(G)
    build(cs, 100)                               # coinbase of block 1 matured at 101
    c1 = next(k for k, v in cs.utxo.items() if v[2] == 1)
    t1 = spend([c1], [10 * COIN, 40 * COIN])
    t2 = spend([(t1.txid, 0)], [10 * COIN])
    good = [cb(101), t1, t2]
    h = header(cs.tip, good)
    before = snapshot(cs)
    with pytest.raises(ValueError):
        cs.connect(h, [good[0], good[2], good[1]])
    assert snapshot(cs) == before
    cs.connect(h, good)
    assert cs.height == 101


def test_invalid_tx_leaves_state_unchanged():
    cs = ChainState(G)
    build(cs, 1)
    bad = [cb(2), spend([(b"\x22" * 32, 0)], [1])]   # input that does not exist
    before = snapshot(cs)
    with pytest.raises(KeyError):
        cs.connect(header(cs.tip, bad), bad)
    assert snapshot(cs) == before


def test_halving_interval_of_state_is_used():
    # interval 2: block 1 pays 50 BTC, block 2 already 25 → a coinbase claiming 50 must be rejected
    cs = ChainState(G, halving_interval=2)
    build(cs, 1)
    txs = [cb(2, amount=50 * COIN)]
    before = snapshot(cs)
    with pytest.raises(ValueError):
        cs.connect(header(cs.tip, txs), txs)
    assert snapshot(cs) == before
    ok = [cb(2, amount=25 * COIN)]
    cs.connect(header(cs.tip, ok), ok)


def test_regtest_halving_at_150():
    cs = ChainState(G, REG_TEST_HALVING)
    build(cs, 149)
    txs = [cb(150, amount=50 * COIN)]
    with pytest.raises(ValueError):
        cs.connect(header(cs.tip, txs), txs)


@pytest.mark.parametrize("n_before,ok", [(99, False), (100, True)])
def test_maturity_by_state_height(n_before, ok):
    # coinbase of block 1 is spent in block n_before+1: allowed from height 101
    cs = ChainState(G)
    build(cs, n_before)
    c1 = next(k for k, v in cs.utxo.items() if v[2] == 1)
    txs = [cb(n_before + 1), spend([c1], [50 * COIN])]
    h = header(cs.tip, txs)
    if ok:
        cs.connect(h, txs)
    else:
        before = snapshot(cs)
        with pytest.raises(ValueError):
            cs.connect(h, txs)
        assert snapshot(cs) == before


# ================= disconnect =================

def test_disconnect_tip_restores_previous_state():
    cs = ChainState(G)
    build(cs, 2)
    before = snapshot(cs)
    txs = [cb(3)]
    h = header(cs.tip, txs)
    cs.connect(h, txs)
    cs.disconnect(h)
    assert snapshot(cs) == before


def test_disconnect_not_tip_rejected():
    cs = ChainState(G)
    blocks = build(cs, 3)
    before = snapshot(cs)
    h1, _, _ = blocks[0]
    with pytest.raises(ValueError):
        cs.disconnect(h1)
    assert snapshot(cs) == before


def test_disconnect_all_back_to_genesis():
    cs = ChainState(G)
    blocks = build(cs, 50)
    for h, _, _ in reversed(blocks):
        cs.disconnect(h)
    assert snapshot(cs) == ({}, G, 0, {})


def test_reorg_a_to_b():
    # 101 ─ 102a  →  disconnect 102a, connect 102b
    cs = ChainState(G)
    build(cs, 1)
    parent = cs.tip
    a = [cb(2, salt=b"A")]
    b = [cb(2, salt=b"B")]
    ha, hb = header(parent, a), header(parent, b)
    cs.connect(ha, a)
    cs.disconnect(ha)
    cs.connect(hb, b)
    assert cs.tip == hb.hash() and cs.height == 2
    keys = set(cs.utxo)
    assert (b[0].txid, 0) in keys and (a[0].txid, 0) not in keys


def test_reorg_then_extend_new_branch():
    cs = ChainState(G)
    build(cs, 1)
    parent = cs.tip
    a, b = [cb(2, salt=b"A")], [cb(2, salt=b"B")]
    ha, hb = header(parent, a), header(parent, b)
    cs.connect(ha, a)
    cs.disconnect(ha)
    cs.connect(hb, b)
    c = [cb(3)]
    with pytest.raises(ValueError):
        cs.connect(header(ha.hash(), c), c)      # cannot extend the old branch
    cs.connect(header(hb.hash(), c), c)
    assert cs.height == 3


def test_disconnect_genesis_rejected_state_unchanged():
    # genesis is not rolled back; rejected BEFORE any change (tip must not become genesis's prev = zeros)
    g = Block(1, bytes(32), bytes(32), 0, BITS, 0)
    cs = ChainState(g.hash())
    with pytest.raises(ValueError):
        cs.disconnect(g)
    assert snapshot(cs) == ({}, g.hash(), 0, {})


def test_disconnect_genesis_with_nonempty_table_untouched():
    g = Block(1, bytes(32), bytes(32), 0, BITS, 0)
    cs = ChainState(g.hash())
    k = (b"\x33" * 32, 0)
    cs.utxo[k] = (1, SPK, 0, 1)
    cs.undo[g.hash()] = {k: None}                # even if an undo entry "exists", genesis is not rolled back
    before = snapshot(cs)
    with pytest.raises(ValueError):
        cs.disconnect(g)
    assert snapshot(cs) == before


# ================= undo store =================

def test_undo_empty_at_start_and_default_depth():
    cs = ChainState()
    assert cs.undo == {} and cs.diff_block_length == 288 and ChainState.diff_block_length == 288


def test_connect_stores_returned_diff_under_block_hash():
    cs = ChainState(G)
    txs = [cb(1)]
    h = header(G, txs)
    diff = cs.connect(h, txs)
    assert cs.undo == {h.hash(): diff}


def test_undo_keys_in_height_order():
    cs = ChainState(G)
    blocks = build(cs, 5)
    assert list(cs.undo) == [b[0].hash() for b in blocks]
    assert list(cs.undo.values()) == [b[2] for b in blocks]


def test_disconnect_removes_only_tip_record():
    cs = ChainState(G)
    blocks = build(cs, 3)
    cs.disconnect(blocks[-1][0])
    assert list(cs.undo) == [b[0].hash() for b in blocks[:2]]


def test_eviction_small_depth_keeps_newest():
    cs = ChainState(G)
    cs.diff_block_length = 3                     # an instance attribute overrides the class variable
    blocks = build(cs, 5)
    assert list(cs.undo) == [b[0].hash() for b in blocks[2:]]


def test_eviction_default_288():
    cs = ChainState(G)
    blocks = build(cs, 289)
    assert len(cs.undo) == 288
    assert blocks[0][0].hash() not in cs.undo and blocks[1][0].hash() in cs.undo


def test_exactly_depth_no_eviction():
    cs = ChainState(G)
    cs.diff_block_length = 3
    blocks = build(cs, 3)
    assert list(cs.undo) == [b[0].hash() for b in blocks]


def test_disconnect_deeper_than_storage_rejected_state_unchanged():
    cs = ChainState(G)
    cs.diff_block_length = 3
    blocks = build(cs, 5)
    for h, _, _ in reversed(blocks[2:]):
        cs.disconnect(h)                         # 5, 4, 3 — undo present
    assert cs.height == 2 and cs.undo == {}
    before = snapshot(cs)
    with pytest.raises(KeyError, match="NOT FOUND"):
        cs.disconnect(blocks[1][0])              # block 2 is the tip, but its undo was evicted
    assert snapshot(cs) == before


def test_depth_lowered_on_the_fly_trims_to_limit():
    cs = ChainState(G)
    blocks = build(cs, 10)
    cs.diff_block_length = 3
    blocks += build(cs, 1)
    assert len(cs.undo) == 3
    assert list(cs.undo) == [b[0].hash() for b in blocks[-3:]]


def test_depth_on_instance_does_not_touch_class_or_other_states():
    a, b = ChainState(G), ChainState(G)
    a.diff_block_length = 3
    assert ChainState.diff_block_length == 288 and b.diff_block_length == 288


def test_two_states_do_not_share_undo():
    a, b = ChainState(G), ChainState(G)
    build(a, 2)
    assert b.undo == {}


def test_failed_connect_adds_no_undo():
    cs = ChainState(G)
    build(cs, 1)
    bad = [cb(2), spend([(b"\x22" * 32, 0)], [1])]
    before = snapshot(cs)
    with pytest.raises(KeyError):
        cs.connect(header(cs.tip, bad), bad)
    assert snapshot(cs) == before


def test_duplicate_hash_in_undo_rejected_before_apply():
    # artificially: an entry under the new block's hash already exists → rejected BEFORE apply_block
    cs = ChainState(G)
    build(cs, 1)
    txs = [cb(2)]
    h = header(cs.tip, txs)
    cs.undo[h.hash()] = {"marker": None}
    before = snapshot(cs)
    with pytest.raises(ValueError):
        cs.connect(h, txs)
    assert snapshot(cs) == before


def test_tip_without_undo_record_rejected_state_unchanged():
    cs = ChainState(G)
    blocks = build(cs, 2)
    del cs.undo[cs.tip]                          # entry vanished (e.g. was never written)
    before = snapshot(cs)
    with pytest.raises(KeyError, match="NOT FOUND"):
        cs.disconnect(blocks[-1][0])
    assert snapshot(cs) == before


def test_not_tip_rejected_even_if_undo_exists():
    cs = ChainState(G)
    blocks = build(cs, 3)
    before = snapshot(cs)
    with pytest.raises(ValueError):
        cs.disconnect(blocks[1][0])              # undo for block 2 exists, but it is not the tip
    assert snapshot(cs) == before


def test_reorg_swaps_undo_record():
    cs = ChainState(G)
    build(cs, 1)
    parent = cs.tip
    a, b = [cb(2, salt=b"A")], [cb(2, salt=b"B")]
    ha, hb = header(parent, a), header(parent, b)
    cs.connect(ha, a)
    cs.disconnect(ha)
    db = cs.connect(hb, b)
    assert ha.hash() not in cs.undo and cs.undo[hb.hash()] == db and len(cs.undo) == 2


def test_disconnect_reconnect_same_block_roundtrip():
    cs = ChainState(G)
    blocks = build(cs, 3)
    before = snapshot(cs)
    h, txs, _ = blocks[-1]
    cs.disconnect(h)
    cs.connect(h, txs)
    assert snapshot(cs) == before
