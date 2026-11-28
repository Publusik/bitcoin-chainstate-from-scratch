import pytest

from block_class import (Block, display, count_target, target_to_bits, bits_recalculate, calculate_parent_hash,
                         calculate_merkle_root, create_transaction_tree, merkle_proof_node, verify_merkle_proof, sha256d, _check_hashes)

H_974676 = "0060d237b27c3cd6dbda4503da3ab5215a967b57b27307ab14f200000000000000000000b5148369a50a0df71a3e3d5ddda167bdc3f89d13f92ef9aa3256241e43168a0f4e86ec6aace50117cc96b6e7"
H_973727 = "00a04b20f3f9aa1aaa2bb91f5d8acd5112a3c428814c3e4087ff0100000000000000000042ab8f9c176bd1993227e826305521f4c23f96b9dfb66354b08bab9f8a004d309297e36a9300021765ed2b3c"
H_973728 = "00e06620044f3b4ed568ef68218ced65c5f370ee81736922b732010000000000000000005c99018695acc6a1822dd070138fe75e77d0b3e17f0e3d3d5e595faeeb5ed791329be36aace501170839ffa9"


def test_round_trip():
    # parse -> serialize returns the same 80 bytes
    for h in (H_974676, H_973727, H_973728):
        raw = bytes.fromhex(h)
        assert Block.parse(raw).serialize() == raw


def test_fields_974676():
    b = Block.from_hex(H_974676)
    assert b.nonce == 3887503052
    assert b.bits == bytes.fromhex("ace50117")      # raw bytes
    assert b.bits_exp == 0x17
    assert b.bits_coef == 0x01e5ac
    assert display(b.prev_block_hash) == "00000000000000000000f214ab0773b2577b965a21b53ada0345dadbd63c7cb2"


def test_hash_matches_explorer():
    b = Block.from_hex(H_974676)
    assert display(b.hash()) == "00000000000000000001c298b5327120e8594459955ad6bbde7ce36decadfd65"


def test_chain_link():
    assert Block.from_hex(H_973728).prev_block_hash == Block.from_hex(H_973727).hash()


def test_hash_changes_with_nonce():
    b = Block.from_hex(H_974676)
    old = b.hash()
    b.nonce += 1
    assert b.hash() != old


@pytest.mark.parametrize("bad, err", [
    (H_974676, TypeError),                      # str instead of bytes in parse
    (bytes.fromhex(H_974676)[:79], ValueError), # 79 bytes
    (bytes.fromhex(H_974676) + b"\x00", ValueError),
])
def test_parse_rejects(bad, err):
    with pytest.raises(err):
        Block.parse(bad)


def test_from_hex_rejects():
    with pytest.raises(TypeError):
        Block.from_hex(bytes.fromhex(H_974676))
    with pytest.raises(ValueError):
        Block.from_hex("zz" * 80)               # not hex
    with pytest.raises(ValueError):
        Block.from_hex(H_974676[:-2])           # 79 bytes


def test_init_rejects_wrong_kinds():
    b = Block.from_hex(H_974676)
    with pytest.raises(TypeError):
        Block(b.version, b.prev_block_hash, b.merkle_root, b.time, "ace50117", b.nonce)  # bits as hex
    with pytest.raises(ValueError):
        Block(b.version, b.prev_block_hash, b.merkle_root, b.time, b.bits, 2**32)        # nonce > 4 bytes


def test_target_974676():
    # 0x01e5ac * 256^20, 54 decimal digits
    t = Block.from_hex(H_974676).target
    assert t == 181711421572625821626100542621280900399861404933292032
    assert len(str(t)) == 54


def test_target_follows_bits():
    # target is computed from bits every time: change bits -> target changes
    b = Block.from_hex(H_974676)
    b.bits = bytes.fromhex("ffff001d")          # raw bytes of the easiest target
    assert b.target == 0xffff * 256**26


def test_pow_real_block_passes():
    assert Block.from_hex(H_974676).job_is_done() is True


def test_pow_fails_with_other_nonce():
    b = Block.from_hex(H_974676)
    b.nonce += 1
    assert b.job_is_done() is False


def test_pow_all_three_blocks():
    for h in (H_974676, H_973727, H_973728):
        assert Block.from_hex(h).job_is_done() is True


def test_difficulty_974676():
    assert Block.from_hex(H_974676).difficulty == pytest.approx(148364561003867.4, rel=1e-12)


def test_difficulty_one_for_easiest_bits():
    b = Block.from_hex(H_974676)
    b.bits = bytes.fromhex("ffff001d")          # raw bytes of the easiest target
    assert b.difficulty == 1.0


# ---- packing target -> bits ----

@pytest.mark.parametrize("bits_hex", [
    "ace50117",   # 974676, top byte 0x01 < 0x80
    "ffff001d",   # difficulty 1, the sign rule kicks in
    "93000217",   # 971712
])
def test_pack_known_bits(bits_hex):
    bits = bytes.fromhex(bits_hex)
    assert target_to_bits(count_target(bits)) == bits


def test_pack_sign_rule_small():
    # target 0x8a1234: top byte 0x8a >= 0x80 -> coefficient (number) 0x008a12, exp 3+1 = 4
    # coefficient little-endian -> raw bytes 12 8a 00, then the exp byte 04
    # (NOT a symmetric example: 00 80 00 reads the same both ways and would miss a byte-order bug)
    assert target_to_bits(0x8a1234) == bytes.fromhex("128a0004")


def test_pack_is_lossy_rounds_down():
    # lower bytes are dropped: target -> bits -> target gives less or equal, never more
    t = 0x01e5ac * 256**20 + 12345
    t2 = count_target(target_to_bits(t))
    assert t2 == 0x01e5ac * 256**20
    assert t2 <= t


def test_pack_result_is_4_bytes():
    assert len(target_to_bits(0x01e5ac * 256**20)) == 4


# ---- difficulty retarget ----

H_971712 = "006005202e5ea9d74cd63c1fb65514e47c38f2a4767ad8d6ae51000000000000000000003d63f20e90eb3b43e72ea91858f41d1d92103442acfa6106400e04e08f4d94df8b1ad26a930002176d7224e8"
TWO_WEEKS = 1_209_600


def test_retarget_real_period():
    # period 971712..973727 -> bits of block 973728
    first, last = Block.from_hex(H_971712), Block.from_hex(H_973727)
    assert last.time - first.time == 1146119
    new_bits = bits_recalculate(first, last)
    assert new_bits == bytes.fromhex("ace50117")
    assert new_bits == Block.from_hex(H_973728).bits


def _last_after(first: Block, seconds: int) -> Block:
    last = Block.from_hex(H_973727)
    last.time = first.time + seconds
    return last


@pytest.mark.parametrize("seconds", [1, 86_400, TWO_WEEKS // 4 - 1, -1000])
def test_retarget_clamp_fast(seconds):
    # faster than 3.5 days (even negative time) -> treated as exactly 3.5 days: target / 4
    first = Block.from_hex(H_971712)
    assert bits_recalculate(first, _last_after(first, seconds)) == target_to_bits(first.target // 4)


@pytest.mark.parametrize("seconds", [TWO_WEEKS * 4 + 1, TWO_WEEKS * 20])
def test_retarget_clamp_slow(seconds):
    # slower than 8 weeks -> treated as exactly 8 weeks: target * 4
    first = Block.from_hex(H_971712)
    assert bits_recalculate(first, _last_after(first, seconds)) == target_to_bits(first.target * 4)


def test_retarget_exactly_two_weeks_keeps_bits():
    first = Block.from_hex(H_971712)
    assert bits_recalculate(first, _last_after(first, TWO_WEEKS)) == first.bits


def test_retarget_returns_4_raw_bytes():
    first = Block.from_hex(H_971712)
    for s in (1, TWO_WEEKS, TWO_WEEKS * 20):
        r = bits_recalculate(first, _last_after(first, s))
        assert type(r) is bytes and len(r) == 4


# ---- Merkle ----

PB_LEFT = bytes.fromhex("c117ea8ec828342f4dfb0ad6bd140e03a50720ece40169ee38bdc15d9eb64cf5")   # raw
PB_RIGHT = bytes.fromhex("c131474164b412e3406696da1ee20ab0fc9bf41c8f05fa8ceea7a08d672d7cc5")  # raw
PB_PARENT = bytes.fromhex("8b30c5ba100f6f2e5ad1e2a742e5020491240f8eb514fe97c713c31718ad7ecd") # raw


def test_parent_pb_vector():
    assert calculate_parent_hash(PB_LEFT, PB_RIGHT) == PB_PARENT


def test_parent_order_matters():
    assert calculate_parent_hash(PB_RIGHT, PB_LEFT) != PB_PARENT


def test_parent_is_32_raw_bytes():
    p = calculate_parent_hash(PB_LEFT, PB_RIGHT)
    assert type(p) is bytes and len(p) == 32


def test_parent_of_twin():
    # duplication: the parent of a node with itself is a plain sha256d of 64 bytes
    from block_class import sha256d
    assert calculate_parent_hash(PB_LEFT, PB_LEFT) == sha256d(PB_LEFT * 2)


@pytest.mark.parametrize("left, right, err", [
    (PB_LEFT.hex(), PB_RIGHT, TypeError),            # hex string instead of bytes
    (PB_LEFT, bytearray(PB_RIGHT), TypeError),
    (PB_LEFT.hex().encode(), PB_RIGHT, ValueError),  # 64 bytes of text instead of 32 raw
    (PB_LEFT[:31], PB_RIGHT, ValueError),
    (PB_LEFT, PB_RIGHT + b"\x00", ValueError),
])
def test_parent_rejects(left, right, err):
    with pytest.raises(err):
        calculate_parent_hash(left, right)


# ---------- Merkle root ----------
import json
from math import ceil, log2
from pathlib import Path

SANDBOX = Path(__file__).resolve().parent / "data"


# ---- boundary: explorer hex -> raw bytes, ONCE at load time ----
def from_display(txids_display: list[str]) -> list[bytes]:
    return [bytes.fromhex(t)[::-1] for t in txids_display]


def load_100025():
    d = json.loads((SANDBOX / "merkle_small_block.json").read_text())
    return from_display(d["txids_display"]), Block.from_hex(d["header_raw_hex"]).merkle_root


def load_974676():
    txids = json.loads((SANDBOX / "merkle_974676_txids.json").read_text())
    return from_display(txids), Block.from_hex(H_974676).merkle_root


def fake_leaves(n: int) -> list[bytes]:
    # synthetic "txid"s for any N: just 32 bytes, order matters
    return [sha256d(i.to_bytes(4, "little")) for i in range(n)]


# ================= root =================

def test_merkle_small_block_100025():
    # 5 txs: duplication at levels 0 (5->3) and 1 (3->2)
    txids, root = load_100025()
    assert calculate_merkle_root(txids) == root          # both raw, no reversal


def test_merkle_974676():
    txids, root = load_974676()
    assert len(txids) == 2736
    assert calculate_merkle_root(txids) == root


def test_merkle_needs_reversed_input():
    # txid from the explorer without [::-1] gives a different root
    d = json.loads((SANDBOX / "merkle_small_block.json").read_text())
    wrong_form = [bytes.fromhex(t) for t in d["txids_display"]]
    assert calculate_merkle_root(wrong_form) != load_100025()[1]


def test_merkle_single_tx_is_root():
    # genesis: a single tx (coinbase) -> root = its txid
    genesis_display = "4a5e1e4baab89f3a32518a88c31bc87f618f76673e2cc77ab2127b7afdeda33b"
    assert display(calculate_merkle_root(from_display([genesis_display]))) == genesis_display


def test_merkle_does_not_mutate_input():
    txids, _ = load_100025()
    before = list(txids)
    calculate_merkle_root(txids)
    assert txids == before                              # 5, not 6 with the duplicate


def test_merkle_order_matters():
    txids, _ = load_100025()
    assert calculate_merkle_root(txids) != calculate_merkle_root(txids[::-1])


def test_merkle_odd_duplicate_collision():
    # CVE-2012-2459: [a,b,c] and [a,b,c,c] give the SAME root
    t = load_100025()[0][:3]
    assert calculate_merkle_root(t) == calculate_merkle_root(t + [t[-1]])


def test_merkle_empty_raises():
    # a block without txs does not exist (coinbase is always there) -> explicit ValueError, not IndexError
    with pytest.raises(ValueError):
        calculate_merkle_root([])


# ================= tree =================

def test_tree_level_sizes_100025():
    # levels already with duplicates: 5 -> [A..E,E]=6, 3 -> [AB,CD,EE,EE]=4, 2, 1
    txids, _ = load_100025()
    assert [len(level) for level in create_transaction_tree(txids)] == [6, 4, 2, 1]


def test_tree_levels_are_lists_of_32_bytes():
    txids, _ = load_100025()
    for level in create_transaction_tree(txids):
        assert type(level) is list
        assert all(type(h) is bytes and len(h) == 32 for h in level)


# ================= merkle proof =================

@pytest.mark.parametrize("loader", [load_100025, load_974676], ids=["100025", "974676"])
def test_proof_every_index_verifies(loader):
    # main link: the node builds, the wallet verifies, for EVERY index
    txids, root = loader()
    for i, txid in enumerate(txids):
        assert verify_merkle_proof(txid, i, merkle_proof_node(txids, i), root), i


@pytest.mark.parametrize("n", list(range(1, 18)) + [2735, 2736, 2737])
def test_proof_length_is_ceil_log2(n):
    # depth formula independent of the code: 1 -> 0, 2 -> 1, 3..4 -> 2, 5..8 -> 3, 2736 -> 12
    leaves = fake_leaves(n)
    expected = ceil(log2(n))
    for i in {0, n // 2, n - 1}:
        assert len(merkle_proof_node(leaves, i)) == expected


@pytest.mark.parametrize("n", range(1, 18))
def test_proof_every_index_synthetic(n):
    # all tree shapes up to 17 leaves (odd counts at different levels)
    leaves = fake_leaves(n)
    root = calculate_merkle_root(leaves)
    for i in range(n):
        assert verify_merkle_proof(leaves[i], i, merkle_proof_node(leaves, i), root)


def test_proof_known_C_and_E_100025():
    # independently by hand from calculate_parent_hash: C (2) -> [D, AB, EEEE]; E (4) -> [E, EE, ABCD]
    (A, B, C, D, E), _ = load_100025()
    P = calculate_parent_hash
    AB, CD, EE = P(A, B), P(C, D), P(E, E)
    ABCD, EEEE = P(AB, CD), P(EE, EE)
    assert merkle_proof_node([A, B, C, D, E], 2) == [D, AB, EEEE]
    assert merkle_proof_node([A, B, C, D, E], 4) == [E, EE, ABCD]


def test_proof_single_tx_is_empty():
    # 1 tx: no siblings, the txid is the root
    (t,) = fake_leaves(1)
    assert merkle_proof_node([t], 0) == []
    assert verify_merkle_proof(t, 0, [], t)


def test_verify_rejects_tampered_proof():
    # replacing any ONE byte of any sibling -> False (SHA-256 avalanche)
    txids, root = load_974676()
    i = 1234
    proof = merkle_proof_node(txids, i)
    for k in range(len(proof)):
        bad = list(proof)
        bad[k] = bytes([bad[k][0] ^ 1]) + bad[k][1:]
        assert not verify_merkle_proof(txids[i], i, bad, root), k


def test_verify_rejects_wrong_index():
    # same proof, but the other concatenation side -> False
    txids, root = load_100025()
    proof = merkle_proof_node(txids, 2)
    assert not verify_merkle_proof(txids[2], 3, proof, root)


def test_verify_rejects_proof_of_other_tx():
    txids, root = load_100025()
    assert not verify_merkle_proof(txids[2], 2, merkle_proof_node(txids, 3), root)


def test_verify_rejects_foreign_txid():
    # a foreign transaction with a valid proof for C -> False
    txids, root = load_100025()
    foreign = load_974676()[0][0]
    assert not verify_merkle_proof(foreign, 2, merkle_proof_node(txids, 2), root)


def test_verify_rejects_other_block_root():
    txids, _ = load_100025()
    other_root = load_974676()[1]
    assert not verify_merkle_proof(txids[0], 0, merkle_proof_node(txids, 0), other_root)


@pytest.mark.parametrize("index", [-1, 5, 6, 100])
def test_proof_rejects_index_out_of_range(index):
    # 5 txs: 0..4 allowed; 5 is the slot of the duplicate E, not an existing transaction
    txids, _ = load_100025()
    with pytest.raises(ValueError):
        merkle_proof_node(txids, index)


def test_proof_does_not_mutate_input_and_still_rejects_5():
    # after several calls the list is still 5 long, and index 5 is still rejected
    txids, _ = load_100025()
    before = list(txids)
    for i in range(5):
        merkle_proof_node(txids, i)
    calculate_merkle_root(txids)
    assert txids == before
    with pytest.raises(ValueError):
        merkle_proof_node(txids, 5)


# ================= Block methods (the header checks its own merkle_root) =================

def test_block_merkle_root_matches():
    txids, _ = load_974676()
    block = Block.from_hex(H_974676)
    assert block.merkle_root_matches(txids)
    assert not block.merkle_root_matches(txids[:-1])          # without the last tx
    assert not block.merkle_root_matches(txids[::-1])         # different order
    assert not block.merkle_root_matches(load_100025()[0])    # txid of another block


def test_block_contains_tx_every_index_100025():
    d = json.loads((SANDBOX / "merkle_small_block.json").read_text())
    block = Block.from_hex(d["header_raw_hex"])
    txids = from_display(d["txids_display"])
    for i, txid in enumerate(txids):
        proof = merkle_proof_node(txids, i)     # "node", outside the class
        assert block.contains_tx(txid, i, proof), i


def test_block_contains_tx_rejects():
    txids, _ = load_974676()
    block = Block.from_hex(H_974676)
    i = 1234
    proof = merkle_proof_node(txids, i)
    assert block.contains_tx(txids[i], i, proof)
    assert not block.contains_tx(txids[i], i + 1, proof)                 # foreign index
    assert not block.contains_tx(load_100025()[0][0], i, proof)          # foreign tx
    other = Block.from_hex(json.loads((SANDBOX / "merkle_small_block.json").read_text())["header_raw_hex"])
    assert not other.contains_tx(txids[i], i, proof)                     # foreign header


# ================= _check_hashes (input data) =================
G = bytes(32)


def test_check_hashes_accepts_good():
    assert _check_hashes([G]) is None
    assert _check_hashes(fake_leaves(5)) is None


@pytest.mark.parametrize("bad, err", [
    (["ab" * 32], TypeError),          # hex string instead of bytes
    ([bytearray(32)], TypeError),      # bytearray is not bytes
    ([bytes(31)], ValueError),
    ([bytes(33)], ValueError),
    ([G, G, b"junk"], ValueError),     # bad element NOT first
    ([G, None], TypeError),
    ([], ValueError),
])
def test_check_hashes_rejects(bad, err):
    with pytest.raises(err):
        _check_hashes(bad)


def test_check_hashes_one_form_only():
    # the second input form is no longer accepted - nothing is skipped silently
    with pytest.raises(TypeError):
        _check_hashes([G], b"junk")


@pytest.mark.parametrize("bad", [["не хеш"], [bytes(31)], [G, G, "x"]])
def test_tree_rejects_bad_txids(bad):
    # hole: 1 "tx" used to be returned as the root with no validation at all
    with pytest.raises((TypeError, ValueError)):
        create_transaction_tree(bad)


@pytest.mark.parametrize("txid, proof, root", [
    ("abc", [], "abc"),                 # hole: used to return True
    (G.hex(), [], G.hex()),             # hex strings instead of raw bytes
    (G, [], bytes(31)),                 # root of wrong length
    (G, ["x"], G),                      # garbage in the proof
    (G, [G, b"junk"], G),               # garbage not first in the proof
])
def test_verify_rejects_bad_input(txid, proof, root):
    with pytest.raises((TypeError, ValueError)):
        verify_merkle_proof(txid, 0, proof, root)


def test_verify_empty_proof_real_hash_ok():
    # an empty proof is legal: a block with 1 tx, txid == root
    assert verify_merkle_proof(G, 0, [], G)
    assert not verify_merkle_proof(G, 0, [], sha256d(G))
