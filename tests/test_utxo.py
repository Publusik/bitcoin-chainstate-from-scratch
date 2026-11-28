"""Tests for UTXO.py. Txs are synthetic, built via the constructor — signatures are not checked.

Contract (change layer instead of a copy of the table):
  apply_transaction(utxo, tx, height, deleted, added) -> fee
    * never modifies utxo;
    * deleted: set of keys that the tx spent from the old table;
    * added:   dict key -> record, created in this block (not yet in utxo);
    * a record born and spent in the same block simply disappears from added
      (does NOT end up in deleted — it was never in utxo).
  apply_block(utxo, txs, height, ...) — builds the layer and commits it into utxo at the end.
"""
import copy

import pytest

from tx_class import Transaction
import utxo as UTXO
from utxo import apply_transaction, apply_block, disconnect_block

FF4 = 0xffffffff
ZERO32 = bytes(32)
SPK = b"\x76\xa9\x14" + bytes(20) + b"\x88\xac"   # P2PKH frame, the contents do not matter
BAD = (KeyError, ValueError)


def coinbase(amounts, tag=b"\x01\x01"):
    return Transaction(1, [[ZERO32, FF4, tag, FF4]], [[a, SPK] for a in amounts], 0)


def spend(outpoints, amounts):
    return Transaction(1, [[t, v, b"", FF4] for t, v in outpoints], [[a, SPK] for a in amounts], 0)


def commit(utxo, deleted, added):
    """Same as what apply_block does at the end — for "across several blocks" tests."""
    for k in deleted:
        del utxo[k]
    utxo.update(added)


@pytest.fixture
def table():
    """Table with a coinbase at height 1 (2 outputs) — matured from height 101. Built by hand, without user code."""
    cb = coinbase([30, 20])
    utxo = {(cb.txid, 0): (30, SPK, 1, 1), (cb.txid, 1): (20, SPK, 1, 1)}
    return utxo, cb


# --- utxo is not touched ----------------------------------------------------------
def test_coinbase_goes_to_added_not_utxo():
    utxo, d, a = {}, set(), {}
    cb = coinbase([30, 20])
    assert apply_transaction(utxo, cb, 5, d, a) == 0
    assert utxo == {}
    assert d == set()
    assert a == {(cb.txid, 0): (30, SPK, 5, 1), (cb.txid, 1): (20, SPK, 5, 1)}


def test_spend_goes_to_layer_utxo_untouched(table):
    utxo, cb = table
    before = copy.deepcopy(utxo)
    d, a = set(), {}
    b = spend([(cb.txid, 0)], [25, 4])
    assert apply_transaction(utxo, b, 101, d, a) == 1
    assert utxo == before                              # old value is kept → undo will take it
    assert d == {(cb.txid, 0)}                         # (cb,1) was not touched
    assert a == {(b.txid, 0): (25, SPK, 101, 0), (b.txid, 1): (4, SPK, 101, 0)}


def test_uses_callers_set_and_dict():
    # the layer holds exactly the objects that were passed in (not new ones created inside)
    d, a = set(), {}
    apply_transaction({}, coinbase([10]), 1, d, a)
    assert len(a) == 1
    d2, a2 = set(), {}
    apply_transaction({}, coinbase([10], tag=b"\x01\x02"), 1, d2, a2)
    assert len(a) == 1 and len(a2) == 1


def test_coinbase_deletes_nothing(table):
    utxo, _ = table
    d, a = set(), {}
    apply_transaction(utxo, coinbase([50], tag=b"\x01\x02"), 2, d, a)
    assert d == set() and len(a) == 1


# --- what a coinbase is --------------------------------------------------------------
def test_zero_prev_but_vout_zero_is_not_coinbase():
    with pytest.raises(BAD):
        apply_transaction({}, spend([(ZERO32, 0)], [1]), 1, set(), {})


def test_null_outpoint_in_multi_input_tx_is_not_coinbase(table):
    utxo, cb = table
    before = copy.deepcopy(utxo)
    with pytest.raises(BAD):
        apply_transaction(utxo, spend([(cb.txid, 0), (ZERO32, FF4)], [1]), 200, set(), {})
    assert utxo == before


def test_null_outpoint_first_plus_real_input_is_not_coinbase(table):
    # without the len == 1 check such a tx would "pose" as a coinbase and delete nothing
    utxo, cb = table
    d, a = set(), {}
    with pytest.raises(BAD):
        apply_transaction(utxo, spend([(ZERO32, FF4), (cb.txid, 0)], [1]), 200, d, a)


# --- ordinary spend -------------------------------------------------------------
def test_two_inputs_same_parent_different_vout(table):
    utxo, cb = table
    d, a = set(), {}
    b = spend([(cb.txid, 0), (cb.txid, 1)], [49])
    assert apply_transaction(utxo, b, 101, d, a) == 1
    assert d == {(cb.txid, 0), (cb.txid, 1)}
    assert set(a) == {(b.txid, 0)}


def test_zero_fee_allowed(table):
    utxo, cb = table
    assert apply_transaction(utxo, spend([(cb.txid, 0)], [30]), 101, set(), {}) == 0


# --- layer: child in the same block ---------------------------------------------------
def test_child_spends_parent_from_added(table):
    utxo, cb = table
    d, a = set(), {}
    b = spend([(cb.txid, 0)], [30])
    c = spend([(b.txid, 0)], [29])
    apply_transaction(utxo, b, 101, d, a)
    assert apply_transaction(utxo, c, 101, d, a) == 1   # input amount taken from added
    assert (b.txid, 0) not in a                          # born and died in the block → vanished
    assert (b.txid, 0) not in d                          # NOT put in deleted: it was not in utxo
    assert d == {(cb.txid, 0)}
    assert set(a) == {(c.txid, 0)}


def test_chain_of_three_in_one_block(table):
    utxo, cb = table
    d, a = set(), {}
    b = spend([(cb.txid, 0)], [30])
    c = spend([(b.txid, 0)], [29])
    e = spend([(c.txid, 0)], [27])
    for tx in (b, c, e):
        apply_transaction(utxo, tx, 101, d, a)
    assert d == {(cb.txid, 0)}
    assert set(a) == {(e.txid, 0)}


def test_child_takes_only_one_of_two_parent_outputs(table):
    utxo, cb = table
    d, a = set(), {}
    b = spend([(cb.txid, 0)], [20, 10])
    c = spend([(b.txid, 1)], [9])
    apply_transaction(utxo, b, 101, d, a)
    apply_transaction(utxo, c, 101, d, a)
    assert set(a) == {(b.txid, 0), (c.txid, 0)}


def test_input_from_added_and_from_utxo_together(table):
    utxo, cb = table
    d, a = set(), {}
    b = spend([(cb.txid, 0)], [30])
    c = spend([(b.txid, 0), (cb.txid, 1)], [45])          # 30 from added + 20 from utxo
    apply_transaction(utxo, b, 101, d, a)
    assert apply_transaction(utxo, c, 101, d, a) == 5
    assert d == {(cb.txid, 0), (cb.txid, 1)}
    assert set(a) == {(c.txid, 0)}


def test_spend_already_deleted_in_this_block_rejected(table):
    # utxo is not modified yet → without the deleted check the second spend would pass
    utxo, cb = table
    d, a = set(), {}
    apply_transaction(utxo, spend([(cb.txid, 0)], [30]), 101, d, a)
    with pytest.raises(BAD):
        apply_transaction(utxo, spend([(cb.txid, 0)], [29]), 101, d, a)


def test_spend_already_spent_child_output_rejected(table):
    # (b,0) was born and already spent in the block → neither in added nor in utxo
    utxo, cb = table
    d, a = set(), {}
    b = spend([(cb.txid, 0)], [30])
    apply_transaction(utxo, b, 101, d, a)
    apply_transaction(utxo, spend([(b.txid, 0)], [29]), 101, d, a)
    with pytest.raises(BAD):
        apply_transaction(utxo, spend([(b.txid, 0)], [28]), 101, d, a)


def test_coinbase_of_this_block_is_unripe():
    # coinbase of the current block sits in added → maturity must be checked there too
    d, a = set(), {}
    cb = coinbase([50])
    apply_transaction({}, cb, 300, d, a)
    with pytest.raises(ValueError):
        apply_transaction({}, spend([(cb.txid, 0)], [50]), 300, d, a)


# --- rejections ----------------------------------------------------------------------
def test_missing_input_rejected(table):
    utxo, _ = table
    before = copy.deepcopy(utxo)
    with pytest.raises(BAD):
        apply_transaction(utxo, spend([(b"\xaa" * 32, 0)], [1]), 101, set(), {})
    assert utxo == before


def test_third_input_missing(table):
    utxo, cb = table
    before = copy.deepcopy(utxo)
    with pytest.raises(BAD):
        apply_transaction(utxo, spend([(cb.txid, 0), (cb.txid, 1), (b"\xaa" * 32, 7)], [1]), 101, set(), {})
    assert utxo == before


def test_duplicate_outpoint_in_one_tx_rejected(table):
    utxo, cb = table
    with pytest.raises(BAD):
        apply_transaction(utxo, spend([(cb.txid, 0), (cb.txid, 0)], [50]), 101, set(), {})


def test_duplicate_added_outpoint_in_one_tx_rejected(table):
    # the same output from added twice in one tx (CVE-2018-17144, but for the child)
    utxo, cb = table
    d, a = set(), {}
    b = spend([(cb.txid, 0)], [30])
    apply_transaction(utxo, b, 101, d, a)
    with pytest.raises(BAD):
        apply_transaction(utxo, spend([(b.txid, 0), (b.txid, 0)], [60]), 101, d, a)


def test_outputs_more_than_inputs_rejected(table):
    utxo, cb = table
    with pytest.raises(ValueError):
        apply_transaction(utxo, spend([(cb.txid, 0)], [31]), 101, set(), {})


def test_outputs_more_than_inputs_from_added_rejected(table):
    utxo, cb = table
    d, a = set(), {}
    b = spend([(cb.txid, 0)], [30])
    apply_transaction(utxo, b, 101, d, a)
    with pytest.raises(ValueError):
        apply_transaction(utxo, spend([(b.txid, 0)], [31]), 101, d, a)


def test_already_spent_in_previous_block_rejected(table):
    utxo, cb = table
    d, a = set(), {}
    apply_transaction(utxo, spend([(cb.txid, 0)], [30]), 101, d, a)
    commit(utxo, d, a)
    with pytest.raises(BAD):
        apply_transaction(utxo, spend([(cb.txid, 0)], [29]), 102, set(), {})


# --- coinbase maturity (Core: nSpendHeight - coin.nHeight < 100 → reject) --
@pytest.mark.parametrize("height", [1, 2, 50, 100])
def test_unripe_coinbase_rejected(table, height):
    utxo, cb = table
    with pytest.raises(ValueError):
        apply_transaction(utxo, spend([(cb.txid, 0)], [30]), height, set(), {})


def test_coinbase_ripe_exactly_at_101(table):
    utxo, cb = table
    assert apply_transaction(utxo, spend([(cb.txid, 0)], [30]), 101, set(), {}) == 0


# --- empty txs (CheckTransaction: vin/vout must not be empty) ------------------------
@pytest.mark.parametrize("ins,outs", [([], []), ([], [[0, SPK]]), ([], [[5, SPK]])])
def test_no_inputs_rejected(ins, outs):
    a = {}
    with pytest.raises(ValueError):
        apply_transaction({}, Transaction(1, ins, outs, 0), 1, set(), a)
    assert a == {}


def test_no_outputs_rejected(table):
    utxo, cb = table
    with pytest.raises(ValueError):
        apply_transaction(utxo, Transaction(1, [[cb.txid, 0, b"", FF4]], [], 0), 101, set(), {})


def test_coinbase_without_outputs_rejected():
    with pytest.raises(ValueError):
        apply_transaction({}, Transaction(1, [[ZERO32, FF4, b"\x01\x01", FF4]], [], 0), 1, set(), {})


# ============================ apply_block ====================================
COIN = 100_000_000


def cb_at(height, amounts):
    # tag = height (BIP34-like) → different coinbases get different txids
    return coinbase(amounts, tag=b"\x03" + height.to_bytes(3, "little"))


@pytest.fixture
def chain():
    """Block 1 = coinbase of 50 BTC (mainnet interval by default)."""
    utxo = {}
    cb1 = cb_at(1, [50 * COIN])
    apply_block(utxo, [cb1], 1)
    return utxo, cb1


def test_block_mutates_callers_dict(chain):
    utxo, cb1 = chain
    assert utxo == {(cb1.txid, 0): (50 * COIN, SPK, 1, 1)}


def test_block_keeps_untouched_records(chain):
    # commit does not rebuild the table: foreign entries remain the same object
    utxo, cb1 = chain
    rec = utxo[(cb1.txid, 0)]
    apply_block(utxo, [cb_at(2, [50 * COIN])], 2)
    assert utxo[(cb1.txid, 0)] is rec
    assert len(utxo) == 2


def test_born_and_spent_in_block_not_in_table(chain):
    utxo, cb1 = chain
    b = spend([(cb1.txid, 0)], [50 * COIN])
    c = spend([(b.txid, 0)], [50 * COIN])
    cb = cb_at(101, [50 * COIN])
    apply_block(utxo, [cb, b, c], 101)
    assert set(utxo) == {(cb.txid, 0), (c.txid, 0)}


@pytest.mark.parametrize("txs", [[], ])
def test_empty_block_rejected(txs):
    with pytest.raises(ValueError):
        apply_block({}, txs, 1)


def test_first_not_coinbase_rejected(chain):
    utxo, cb1 = chain
    before = copy.deepcopy(utxo)
    with pytest.raises(ValueError):
        apply_block(utxo, [spend([(cb1.txid, 0)], [50 * COIN])], 101)
    assert utxo == before


def test_second_coinbase_rejected():
    utxo = {}
    with pytest.raises(ValueError):
        apply_block(utxo, [cb_at(1, [1]), coinbase([10**15], tag=b"\xee\xee")], 1)
    assert utxo == {}


# --- coinbase limit = subsidy + fees --------------------------------------
@pytest.mark.parametrize("amount,ok", [(50 * COIN, True), (50 * COIN + 1, False), (0, True), (1, True)])
def test_subsidy_limit_without_fees(amount, ok):
    utxo = {}
    blk = [cb_at(1, [amount])]
    if ok:
        apply_block(utxo, blk, 1)
        assert len(utxo) == 1
    else:
        with pytest.raises(ValueError):
            apply_block(utxo, blk, 1)
        assert utxo == {}


def test_coinbase_limit_sums_all_outputs():
    utxo = {}
    with pytest.raises(ValueError):
        apply_block(utxo, [cb_at(1, [30 * COIN, 20 * COIN + 1])], 1)
    assert utxo == {}


@pytest.mark.parametrize("extra,ok", [(0, True), (1, False), (-7, True)])
def test_fees_from_all_txs_go_to_limit(chain, extra, ok):
    utxo, cb1 = chain
    b = spend([(cb1.txid, 0)], [49 * COIN])              # fee 1 BTC
    c = spend([(b.txid, 0)], [48 * COIN])                # fee 1 BTC (child in the same block)
    cb = cb_at(101, [52 * COIN + extra])                 # limit 50 + 1 + 1
    before = copy.deepcopy(utxo)
    if ok:
        apply_block(utxo, [cb, b, c], 101)
        assert set(utxo) == {(cb.txid, 0), (c.txid, 0)}
    else:
        with pytest.raises(ValueError):
            apply_block(utxo, [cb, b, c], 101)
        assert utxo == before


# --- halving ------------------------------------------------------------------
@pytest.mark.parametrize("height,interval,subsidy", [
    (209_999, 210_000, 50 * COIN), (210_000, 210_000, 25 * COIN), (420_000, 210_000, 1_250_000_000),
    (840_000, 210_000, 312_500_000),                                  # currently 3.125
    (149, 150, 50 * COIN), (150, 150, 25 * COIN), (300, 150, 1_250_000_000),
    (64 * 210_000, 210_000, 0),
])
def test_halving(height, interval, subsidy):
    utxo = {}
    apply_block(utxo, [cb_at(height, [subsidy])], height, interval)
    with pytest.raises(ValueError):
        apply_block({}, [cb_at(height, [subsidy + 1])], height, interval)


def test_default_interval_is_mainnet():
    utxo = {}
    apply_block(utxo, [cb_at(150, [50 * COIN])], 150)   # on regtest it is already 25 here
    assert len(utxo) == 1


# --- block atomicity --------------------------------------------------------
def test_invalid_third_tx_rejects_whole_block(chain):
    utxo, cb1 = chain
    before = copy.deepcopy(utxo)
    b = spend([(cb1.txid, 0)], [49 * COIN])
    c = spend([(b.txid, 0)], [48 * COIN])
    bad = spend([(b"\xaa" * 32, 0)], [1])
    with pytest.raises(BAD):
        apply_block(utxo, [cb_at(101, [50 * COIN]), b, c, bad], 101)
    assert utxo == before


def test_child_before_parent_rejected(chain):
    utxo, cb1 = chain
    before = copy.deepcopy(utxo)
    b = spend([(cb1.txid, 0)], [49 * COIN])
    c = spend([(b.txid, 0)], [48 * COIN])
    with pytest.raises(BAD):
        apply_block(utxo, [cb_at(101, [50 * COIN]), c, b], 101)
    assert utxo == before


def test_double_spend_across_txs_in_block(chain):
    utxo, cb1 = chain
    before = copy.deepcopy(utxo)
    b = spend([(cb1.txid, 0)], [49 * COIN])
    b2 = spend([(cb1.txid, 0)], [48 * COIN])
    with pytest.raises(BAD):
        apply_block(utxo, [cb_at(101, [50 * COIN]), b, b2], 101)
    assert utxo == before


def test_spend_own_coinbase_in_same_block_rejected():
    utxo = {}
    cb = cb_at(1, [50 * COIN])
    with pytest.raises(ValueError):
        apply_block(utxo, [cb, spend([(cb.txid, 0)], [50 * COIN])], 1)
    assert utxo == {}


@pytest.mark.parametrize("height,ok", [(100, False), (101, True)])
def test_maturity_through_blocks(chain, height, ok):
    utxo, cb1 = chain
    blk = [cb_at(height, [50 * COIN]), spend([(cb1.txid, 0)], [50 * COIN])]
    if ok:
        apply_block(utxo, blk, height)
        assert (cb1.txid, 0) not in utxo
    else:
        with pytest.raises(ValueError):
            apply_block(utxo, blk, height)
        assert (cb1.txid, 0) in utxo


# ============================ BIP30 ==========================================
# A duplicate txid is forbidden while the table holds at least one unspent output of it.
def test_bip30_duplicate_coinbase_rejected(table):
    utxo, cb = table
    with pytest.raises(BAD):
        apply_transaction(utxo, coinbase([30, 20]), 5, set(), {})   # byte-for-byte the same coinbase


def test_bip30_partly_spent_duplicate_rejected(table):
    # (cb,0) was spent in block 101, (cb,1) is still alive → reject the duplicate
    utxo, cb = table
    d, a = set(), {}
    apply_transaction(utxo, spend([(cb.txid, 0)], [30]), 101, d, a)
    commit(utxo, d, a)
    with pytest.raises(BAD):
        apply_transaction(utxo, coinbase([30, 20]), 102, set(), {})


def test_bip30_fully_spent_duplicate_allowed(table):
    # both outputs were spent in an earlier block → repeat is allowed (new record, new height)
    utxo, cb = table
    d, a = set(), {}
    apply_transaction(utxo, spend([(cb.txid, 0), (cb.txid, 1)], [50]), 101, d, a)
    commit(utxo, d, a)
    d, a = set(), {}
    apply_transaction(utxo, coinbase([30, 20]), 102, d, a)
    assert a[(cb.txid, 0)] == (30, SPK, 102, 1)
    assert a[(cb.txid, 1)] == (20, SPK, 102, 1)


def test_bip30_regular_tx_output_already_in_utxo_rejected(table):
    utxo, cb = table
    tx = spend([(cb.txid, 0)], [30])
    utxo[(tx.txid, 0)] = (7, SPK, 50, 0)                  # artificial
    with pytest.raises(BAD):
        apply_transaction(utxo, tx, 101, set(), {})


def test_bip30_coinbase_output_already_in_added_rejected():
    # the duplicate is not in utxo yet but in the layer (created earlier in the same block)
    cb = coinbase([30])
    a = {(cb.txid, 0): (1, SPK, 5, 0)}                    # artificial
    with pytest.raises(BAD):
        apply_transaction({}, cb, 5, set(), a)


def test_bip30_regular_tx_output_already_in_added_rejected(table):
    utxo, cb = table
    tx = spend([(cb.txid, 0)], [30])
    a = {(tx.txid, 0): (7, SPK, 101, 0)}                  # artificial
    with pytest.raises(BAD):
        apply_transaction(utxo, tx, 101, set(), a)


def test_bip30_block_with_old_coinbase_rejected(chain):
    utxo, cb1 = chain
    before = copy.deepcopy(utxo)
    with pytest.raises(BAD):
        apply_block(utxo, [cb1], 2)    # block 2 repeats the coinbase of block 1 (like 91842/91812)
    assert utxo == before


# ============================ diff / disconnect_block =========================
# diff = {key: record BEFORE the block}; None = did not exist before the block (block added it) → delete on rollback.
def test_diff_of_coinbase_only_block():
    utxo = {}
    cb = cb_at(1, [30 * COIN, 20 * COIN])
    assert apply_block(utxo, [cb], 1) == {(cb.txid, 0): None, (cb.txid, 1): None}


def test_diff_holds_old_record_of_spent_and_none_of_new(chain):
    utxo, cb1 = chain
    old = utxo[(cb1.txid, 0)]
    b = spend([(cb1.txid, 0)], [50 * COIN])
    cb = cb_at(101, [50 * COIN])
    diff = apply_block(utxo, [cb, b], 101)
    assert diff == {(cb1.txid, 0): old, (cb.txid, 0): None, (b.txid, 0): None}


def test_diff_skips_born_and_spent_in_block(chain):
    utxo, cb1 = chain
    b = spend([(cb1.txid, 0)], [50 * COIN])
    c = spend([(b.txid, 0)], [50 * COIN])
    cb = cb_at(101, [50 * COIN])
    diff = apply_block(utxo, [cb, b, c], 101)
    assert (b.txid, 0) not in diff                        # it was in the table neither before nor after
    assert set(diff) == {(cb1.txid, 0), (cb.txid, 0), (c.txid, 0)}


def test_diff_size_is_block_not_table(chain):
    # 1000 foreign entries must not end up in diff
    utxo, cb1 = chain
    for i in range(1000):
        utxo[(i.to_bytes(32, "big"), 0)] = (1, SPK, 1, 0)
    diff = apply_block(utxo, [cb_at(2, [50 * COIN])], 2)
    assert len(diff) == 1


def test_disconnect_restores_table(chain):
    utxo, cb1 = chain
    before = copy.deepcopy(utxo)
    b = spend([(cb1.txid, 0)], [20 * COIN, 29 * COIN])
    c = spend([(b.txid, 1)], [28 * COIN])
    diff = apply_block(utxo, [cb_at(101, [52 * COIN]), b, c], 101)
    assert utxo != before
    disconnect_block(utxo, diff)
    assert utxo == before


def test_disconnect_empty_diff_changes_nothing(chain):
    utxo, _ = chain
    before = copy.deepcopy(utxo)
    disconnect_block(utxo, {})
    assert utxo == before


def _random_chain(n_blocks, seed):
    """Chain of blocks with spends (including a child in the same block). Returns (utxo, [snapshots before block], [diff])."""
    import random
    rnd = random.Random(seed)
    utxo, snaps, diffs = {}, [], []
    for h in range(1, n_blocks + 1):
        txs = [cb_at(h, [50 * COIN])]
        ripe = [k for k, v in utxo.items() if not (v[3] == 1 and v[2] + 100 > h)]
        rnd.shuffle(ripe)
        for k in ripe[:rnd.randint(0, 3)]:
            amt = utxo[k][0]
            b = spend([k], [amt // 2, amt - amt // 2 - 1])           # fee 1 satoshi
            txs.append(b)
            if rnd.random() < 0.5:                                    # child in the same block
                txs.append(spend([(b.txid, 0)], [amt // 2 - 1]))
        snaps.append(copy.deepcopy(utxo))
        diffs.append(apply_block(utxo, txs, h))          # mainnet interval: subsidy 50 for the whole chain
    return utxo, snaps, diffs


def test_many_blocks_forward_and_back():
    utxo, snaps, diffs = _random_chain(300, seed=1)
    assert len(utxo) > 300                                            # spends really happened
    for snap, diff in zip(reversed(snaps), reversed(diffs)):
        disconnect_block(utxo, diff)
        assert utxo == snap
    assert utxo == {}


def test_disconnect_twice_rejected_and_table_unchanged(chain):
    utxo, cb1 = chain
    diff = apply_block(utxo, [cb_at(101, [50 * COIN]), spend([(cb1.txid, 0)], [50 * COIN])], 101)
    disconnect_block(utxo, diff)
    before = copy.deepcopy(utxo)
    with pytest.raises(BAD):
        disconnect_block(utxo, diff)
    assert utxo == before


def test_disconnect_wrong_order_rejected_and_table_unchanged(chain):
    # block 101 spent the coinbase of block 1 → block 1 cannot be rolled back before 101
    utxo, cb1 = chain
    diff1 = {(cb1.txid, 0): None}
    apply_block(utxo, [cb_at(101, [50 * COIN]), spend([(cb1.txid, 0)], [50 * COIN])], 101)
    before = copy.deepcopy(utxo)
    with pytest.raises(BAD):
        disconnect_block(utxo, diff1)
    assert utxo == before


def test_disconnect_restore_over_existing_rejected():
    utxo = {(b"\x01" * 32, 0): (5, SPK, 1, 0)}
    before = copy.deepcopy(utxo)
    with pytest.raises(BAD):
        disconnect_block(utxo, {(b"\x01" * 32, 0): (7, SPK, 1, 0)})
    assert utxo == before


@pytest.mark.parametrize("bad_last", ["missing_none", "existing_restore"])
def test_disconnect_atomic_error_on_last_key(bad_last):
    # the first keys are valid, the last is not → table is not modified at all
    a, b, c = (b"\x0a" * 32, 0), (b"\x0b" * 32, 0), (b"\x0c" * 32, 0)
    utxo = {a: (1, SPK, 1, 0), c: (3, SPK, 1, 0)}
    before = copy.deepcopy(utxo)
    if bad_last == "missing_none":
        diff = {a: None, b: (2, SPK, 1, 0), (b"\x0d" * 32, 0): None}
    else:
        diff = {a: None, b: (2, SPK, 1, 0), c: (9, SPK, 1, 0)}
    with pytest.raises(BAD):
        disconnect_block(utxo, diff)
    assert utxo == before


def test_disconnect_restores_exact_record():
    k = (b"\x0e" * 32, 3)
    utxo = {}
    disconnect_block(utxo, {k: (123, SPK, 77, 1)})
    assert utxo == {k: (123, SPK, 77, 1)}


def test_layer_intersection_rejected_before_commit(chain, monkeypatch):
    # artificial: the same key in both deleted and added → diff would be silently corrupted
    utxo, cb1 = chain
    k = (cb1.txid, 0)
    def fake(utxo_, tx, height, d, a):
        d.add(k)
        a[k] = (1, SPK, height, 0)
        return 0
    monkeypatch.setattr(UTXO, "apply_transaction", fake)
    before = copy.deepcopy(utxo)
    with pytest.raises(ValueError):
        apply_block(utxo, [cb_at(2, [1])], 2)
    assert utxo == before


# ============================ OP_RETURN (11-26) ===============================
# an output whose scriptPubKey starts with 0x6a does NOT go into the table (Core: IsUnspendable),
# but its amount counts toward the outputs sum (money is burned, not turned into a fee)
OPRET = b"\x6a\x03lab"
COMMIT = b"\x6a\x24\xaa\x21\xa9\xed" + bytes(32)     # witness commitment in the coinbase


def cb_outs(height, outs):
    return Transaction(1, [[ZERO32, FF4, b"\x03" + height.to_bytes(3, "little"), FF4]], outs, 0)


def spend_outs(outpoints, outs):
    return Transaction(1, [[t, v, b"", FF4] for t, v in outpoints], outs, 0)


def test_opret_coinbase_commitment_last_skipped():
    d, a = set(), {}
    cb = cb_outs(1, [[50 * COIN, SPK], [0, COMMIT]])
    apply_transaction({}, cb, 1, d, a)
    assert a == {(cb.txid, 0): (50 * COIN, SPK, 1, 1)}


def test_opret_coinbase_commitment_first_payout_kept():
    # OP_RETURN is not last → outputs AFTER it must also go into the table
    d, a = set(), {}
    cb = cb_outs(1, [[0, COMMIT], [50 * COIN, SPK]])
    apply_transaction({}, cb, 1, d, a)
    assert a == {(cb.txid, 1): (50 * COIN, SPK, 1, 1)}


def test_opret_coinbase_in_middle():
    d, a = set(), {}
    cb = cb_outs(1, [[30 * COIN, SPK], [0, COMMIT], [20 * COIN, SPK]])
    apply_transaction({}, cb, 1, d, a)
    assert set(a) == {(cb.txid, 0), (cb.txid, 2)}


def test_opret_regular_tx_skipped_and_counted_in_fee(chain):
    utxo, cb1 = chain
    d, a = set(), {}
    tx = spend_outs([(cb1.txid, 0)], [[40 * COIN, SPK], [9 * COIN, OPRET]])
    assert apply_transaction(utxo, tx, 101, d, a) == 1 * COIN     # 50 − 40 − 9
    assert a == {(tx.txid, 0): (40 * COIN, SPK, 101, 0)}


def test_opret_regular_tx_first_output():
    utxo = {(b"p" * 32, 0): (10, SPK, 1, 0)}
    d, a = set(), {}
    tx = spend_outs([(b"p" * 32, 0)], [[0, OPRET], [7, SPK]])
    assert apply_transaction(utxo, tx, 5, d, a) == 3
    assert a == {(tx.txid, 1): (7, SPK, 5, 0)}


def test_opret_amount_cannot_go_to_miner(chain):
    # 10 BTC burned in OP_RETURN → fee 0 → coinbase for 50+10 rejected
    utxo, cb1 = chain
    tx = spend_outs([(cb1.txid, 0)], [[40 * COIN, SPK], [10 * COIN, OPRET]])
    before = copy.deepcopy(utxo)
    with pytest.raises(ValueError):
        apply_block(utxo, [cb_at(101, [60 * COIN]), tx], 101)
    assert utxo == before
    apply_block(utxo, [cb_at(101, [50 * COIN]), tx], 101)


def test_opret_amount_counted_against_inputs(chain):
    # input 50, outputs 45 + OP_RETURN 6 = 51 > 50 → rejected
    utxo, cb1 = chain
    tx = spend_outs([(cb1.txid, 0)], [[45 * COIN, SPK], [6 * COIN, OPRET]])
    with pytest.raises(ValueError):
        apply_transaction(utxo, tx, 101, set(), {})


def test_opret_output_cannot_be_spent(chain):
    utxo, cb1 = chain
    tx = spend_outs([(cb1.txid, 0)], [[40 * COIN, SPK], [0, OPRET]])
    apply_block(utxo, [cb_at(101, [50 * COIN]), tx], 101)
    with pytest.raises(KeyError):
        apply_transaction(utxo, spend([(tx.txid, 1)], [0]), 102, set(), {})


def test_opret_born_in_block_cannot_be_spent_in_same_block(chain):
    utxo, cb1 = chain
    tx = spend_outs([(cb1.txid, 0)], [[40 * COIN, SPK], [0, OPRET]])
    child = spend([(tx.txid, 1)], [0])
    before = copy.deepcopy(utxo)
    with pytest.raises(KeyError):
        apply_block(utxo, [cb_at(101, [50 * COIN]), tx, child], 101)
    assert utxo == before


@pytest.mark.parametrize("spk", [b"\x6a", OPRET, COMMIT, b"\x6a" + bytes(100)])
def test_opret_variants_skipped(spk):
    d, a = set(), {}
    cb = cb_outs(1, [[50 * COIN, SPK], [0, spk]])
    apply_transaction({}, cb, 1, d, a)
    assert set(a) == {(cb.txid, 0)}


@pytest.mark.parametrize("spk", [
    b"",                                                   # empty scriptPubKey — valid, do NOT crash
    b"\x51",                                               # OP_TRUE — anyone can spend
    b"\x76\xa9\x14" + b"\x6a" * 20 + b"\x88\xac",          # 6a inside, not first
])
def test_not_opret_kept(spk):
    d, a = set(), {}
    cb = cb_outs(1, [[50 * COIN, spk]])
    apply_transaction({}, cb, 1, d, a)
    assert a == {(cb.txid, 0): (50 * COIN, spk, 1, 1)}


def test_empty_spk_in_regular_tx_kept(chain):
    utxo, cb1 = chain
    d, a = set(), {}
    tx = spend_outs([(cb1.txid, 0)], [[50 * COIN, b""]])
    apply_transaction(utxo, tx, 101, d, a)
    assert a == {(tx.txid, 0): (50 * COIN, b"", 101, 0)}


def test_opret_not_in_diff_and_disconnect_restores(chain):
    utxo, cb1 = chain
    before = copy.deepcopy(utxo)
    cb = cb_outs(101, [[50 * COIN, SPK], [0, COMMIT]])
    tx = spend_outs([(cb1.txid, 0)], [[50 * COIN, SPK], [0, OPRET]])
    diff = apply_block(utxo, [cb, tx], 101)
    assert set(diff) == {(cb.txid, 0), (tx.txid, 0), (cb1.txid, 0)}
    disconnect_block(utxo, diff)
    assert utxo == before


def test_opret_real_regtest_coinbase_one_record():
    # coinbase of block 1 of our regtest: [50 BTC P2PKH, 0 witness commitment]
    raw = bytes.fromhex(
        "020000000001010000000000000000000000000000000000000000000000000000000000000000"
        "ffffffff025100feffffff0200f2052a010000001976a9144317c364ca3ceb526125e68ec28886"
        "079552ee6e88ac0000000000000000266a24aa21a9ede2f61c3f71d1defd3fa999dfa36953755c"
        "690689799962b48bebd836974e8cf90120000000000000000000000000000000000000000000000"
        "000000000000000000000000000")
    cb = Transaction.parse(raw)
    d, a = set(), {}
    apply_transaction({}, cb, 1, d, a)
    assert list(a) == [(cb.txid, 0)]
