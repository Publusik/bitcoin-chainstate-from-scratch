import json
from pathlib import Path

import pytest

from block_class import sha256d, display
from tx_class import Transaction

SANDBOX = Path(__file__).resolve().parent / "data"
TXS = json.loads((SANDBOX / "tx_100025.json").read_text())["txs"]   # 5 txs of block 100025
RAWS = [bytes.fromhex(t["raw_hex"]) for t in TXS]
TXIDS = [t["txid_display"] for t in TXS]                             # [explorer]

FF4 = 0xffffffff
ZERO32 = bytes(32)


def make_tx(script_sig=b"", n_outs=1, script_pubkey=b"", amount=0) -> Transaction:
    # synthetic tx for boundary cases; prev_txid is any 32 bytes
    return Transaction(version=1,
                       tx_ins=[[sha256d(b"parent"), 0, script_sig, FF4]],
                       tx_outs=[[amount, script_pubkey] for _ in range(n_outs)],
                       locktime=0)


# ================= real data: all 5 txs =================

@pytest.mark.parametrize("i", range(5))
def test_round_trip(i):
    # parse -> serialize returns the same bytes
    assert Transaction.parse(RAWS[i]).serialize() == RAWS[i]


@pytest.mark.parametrize("i", range(5))
def test_txid_from_serialize(i):
    # txid = sha256d(concatenation), reversed in the explorer
    assert display(sha256d(Transaction.parse(RAWS[i]).serialize())) == TXIDS[i]


@pytest.mark.parametrize("i", range(5))
def test_from_hex_equals_parse(i):
    a = Transaction.from_hex(TXS[i]["raw_hex"])
    b = Transaction.parse(RAWS[i])
    assert (a.version, a.tx_ins, a.tx_outs, a.locktime) == (b.version, b.tx_ins, b.tx_outs, b.locktime)


def test_counts_all_5():
    # tx1, tx2, tx4: 2 outputs - catches locktime being read inside the outputs loop
    counts = [(len(t.tx_ins), len(t.tx_outs)) for t in map(Transaction.parse, RAWS)]
    assert counts == [(1, 1), (1, 2), (1, 2), (1, 1), (1, 2)]


@pytest.mark.parametrize("i", range(5))
def test_field_types(i):
    t = Transaction.parse(RAWS[i])
    assert type(t.version) is int and type(t.locktime) is int
    for prev, vout, ss, seq in t.tx_ins:
        assert type(prev) is bytes and len(prev) == 32
        assert type(vout) is int and type(seq) is int
        assert type(ss) is bytes
    for amount, spk in t.tx_outs:
        assert type(amount) is int and type(spk) is bytes


# ================= tx3: all fields =================

def test_tx3_fields():
    t = Transaction.parse(RAWS[3])
    assert t.version == 1
    assert t.locktime == 0
    (prev, vout, ss, seq), = t.tx_ins
    (amount, spk), = t.tx_outs
    assert display(prev) == "6359f0868171b1d194cbee1af2f16ea598ae8fad666d9b012c8ed2b79a236ec4"
    assert vout == 0
    assert len(ss) == 139
    assert seq == FF4
    assert amount == 1_000_000            # 0.01 BTC
    assert len(spk) == 25
    assert len(ss) + len(spk) == 224 - 60  # 60 = all fixed fields + 1-byte lengths


def test_tx3_prev_txid_is_raw_not_reversed():
    # in tx bytes prev_txid is stored [raw]; parse must NOT reverse it
    prev = Transaction.parse(RAWS[3]).tx_ins[0][0]
    assert prev == RAWS[3][5:37]


# ================= coinbase (tx0) =================

def test_coinbase_fields():
    t = Transaction.parse(RAWS[0])
    (prev, vout, ss, seq), = t.tx_ins
    assert prev == ZERO32                 # points nowhere
    assert vout == FF4
    assert ss == bytes.fromhex("044c86041b013d")
    assert t.tx_outs[0][0] == 5_000_000_000   # 50 BTC, 2010 subsidy


# ================= compact size: reading =================

@pytest.mark.parametrize("hex_, value, used", [
    ("00", 0, 1),
    ("fc", 252, 1),
    ("fdfd00", 253, 3),
    ("fd0302", 515, 3),                    # example from the developer docs; without little-endian it would be 770
    ("fdffff", 65535, 3),
    ("fe00000100", 65536, 5),
    ("feffffffff", 2**32 - 1, 5),
    ("ff0000000001000000", 2**32, 9),
    ("ffffffffffffffffff", 2**64 - 1, 9),
])
def test_uncompact_size(hex_, value, used):
    data = bytes.fromhex(hex_) + b"\xaa\xbb"       # tail: the cursor must stop before it
    pointer = [0]
    assert Transaction.uncompact_size(pointer, data) == value
    assert pointer[0] == used


@pytest.mark.parametrize("hex_", ["fd", "fd00", "fe000000", "ff00000000000000"])
def test_uncompact_size_truncated(hex_):
    with pytest.raises(ValueError):
        Transaction.uncompact_size([0], bytes.fromhex(hex_))


def test_read_bytes_move_pointer():
    p = [2]
    assert Transaction.read_bytes_move_pointer(p, 3, b"abcdefg") == b"cde"
    assert p == [5]
    with pytest.raises(ValueError):
        Transaction.read_bytes_move_pointer(p, 3, b"abcdefg")   # 2 bytes left


# ================= compact size: writing (via serialize) =================

SS_LEN_AT = 4 + 1 + 32 + 4      # offset of the scriptSig length with 1 input


@pytest.mark.parametrize("n, prefix", [
    (0, "00"),
    (252, "fc"),
    (253, "fdfd00"),
    (65535, "fdffff"),
    (65536, "fe00000100"),     # there used to be a bug here with bit_length() // 8
])
def test_script_length_prefix_and_round_trip(n, prefix):
    raw = make_tx(script_sig=bytes(n)).serialize()
    assert raw[SS_LEN_AT:SS_LEN_AT + len(prefix) // 2].hex() == prefix
    back = Transaction.parse(raw)
    assert len(back.tx_ins[0][2]) == n
    assert back.serialize() == raw


def test_output_count_over_252():
    # the output count is also a compact size: 253 -> fd fd 00
    raw = make_tx(n_outs=253).serialize()
    back = Transaction.parse(raw)
    assert len(back.tx_outs) == 253
    assert back.serialize() == raw


def test_serialize_amount_out_of_range():
    for bad in (-1, 2**64):
        with pytest.raises(OverflowError):
            make_tx(amount=bad).serialize()


def test_serialize_max_amount_ok():
    raw = make_tx(amount=2**64 - 1).serialize()
    assert Transaction.parse(raw).tx_outs[0][0] == 2**64 - 1


# ================= corrupted data =================

def test_trailing_byte_rejected():
    with pytest.raises(ValueError):
        Transaction.parse(RAWS[3] + b"\x00")


def test_every_truncation_rejected():
    # any truncated prefix of tx3 (0..223 bytes) is an error, not a "success"
    for cut in range(len(RAWS[3])):
        with pytest.raises(ValueError):
            Transaction.parse(RAWS[3][:cut])


def test_from_hex_rejects_bytes():
    with pytest.raises(TypeError):
        Transaction.from_hex(RAWS[3])


def test_from_hex_rejects_bad_hex():
    with pytest.raises(ValueError):
        Transaction.from_hex("zz" + TXS[3]["raw_hex"][2:])


def test_parse_returns_class_instance():
    assert type(Transaction.parse(RAWS[0])) is Transaction


# ================= txid (property, raw bytes) =================

@pytest.mark.parametrize("i", range(5))
def test_txid_raw_matches_explorer(i):
    # txid [raw] = reversed txid_display from the explorer
    txid = Transaction.parse(RAWS[i]).txid
    assert type(txid) is bytes and len(txid) == 32
    assert txid == bytes.fromhex(TXIDS[i])[::-1]
    assert display(txid) == TXIDS[i]


def test_txid_is_raw_not_display_form():
    # catches "forgot/extra reversal"
    assert Transaction.parse(RAWS[3]).txid != bytes.fromhex(TXIDS[3])


def test_txid_recomputed_after_change():
    # txid is computed from the current fields, not memoized at creation
    tx = Transaction.parse(RAWS[3])
    before = tx.txid
    tx.locktime += 1
    assert tx.txid != before


def test_merkle_root_from_own_txids():
    # meaning of txid #2: the merkle root of block 100025 is reproduced from OUR txids, without the explorer
    from block_class import Block, calculate_merkle_root
    small = json.loads((SANDBOX / "merkle_small_block.json").read_text())
    header = Block.parse(bytes.fromhex(small["header_raw_hex"]))
    own = [Transaction.parse(r).txid for r in RAWS]
    assert calculate_merkle_root(own) == header.merkle_root


# ================= parse_script_pubkey (scriptPubKey frame) =================
from tx_class import parse_script_pubkey

P2PKH_TX3 = bytes.fromhex("76a9141a63b9abce33453ff15dc58070021d5ff978111a88ac")
H20_TX3 = bytes.fromhex("1a63b9abce33453ff15dc58070021d5ff978111a")
P2PK65 = b"\x41" + b"\x04" + bytes(range(64)) + b"\xac"
P2PK33 = b"\x21" + b"\x02" + bytes(range(32)) + b"\xac"


def test_script_keys_block_100025():
    # tx0 out0 = P2PK (65), the remaining 7 outputs = P2PKH (20)
    got = [parse_script_pubkey(o[1])
           for r in RAWS for o in Transaction.parse(r).tx_outs]
    assert [(t, len(p)) for t, p in got] == [("p2pk", 65)] + [("p2pkh", 20)] * 7
    assert got[0][1][0] == 0x04                 # an uncompressed key starts with 04


def test_script_keys_tx3_payload():
    assert parse_script_pubkey(P2PKH_TX3) == ("p2pkh", H20_TX3)


def test_script_keys_p2pk_both_lengths():
    assert parse_script_pubkey(P2PK65) == ("p2pk", P2PK65[1:-1])
    assert parse_script_pubkey(P2PK33) == ("p2pk", P2PK33[1:-1])


@pytest.mark.parametrize("script, pos", [
    (P2PKH_TX3, 0), (P2PKH_TX3, 1), (P2PKH_TX3, 2), (P2PKH_TX3, 23), (P2PKH_TX3, 24),
    (P2PK65, 0), (P2PK65, 66), (P2PK33, 0), (P2PK33, 34)])
def test_script_keys_any_frame_byte_broken(script, pos):
    # any corrupted byte of the frame -> unknown, the whole script
    s = bytearray(script); s[pos] ^= 0x01; s = bytes(s)
    assert parse_script_pubkey(s) == ("unknown", s)


@pytest.mark.parametrize("script", [P2PKH_TX3, P2PK65, P2PK33])
def test_script_keys_length_off_by_one(script):
    # frame in place, but length ±1 -> unknown
    longer = script[:-1] + b"\x00" + script[-1:]
    shorter = script[:-2] + script[-1:]
    for s in (longer, shorter):
        assert parse_script_pubkey(s) == ("unknown", s)


@pytest.mark.parametrize("hex_", [
    "", "6a", "76", "76a9", "41", "21", "ac", "51",
    "51024e73",                                     # P2A (anchor)
    "a914" + "00" * 20 + "87",                      # P2SH
    "0014" + "00" * 20,                             # P2WPKH
    "6a24aa21a9ed" + "00" * 32])                    # OP_RETURN (witness commitment)
def test_script_keys_other_and_short_are_unknown(hex_):
    # foreign/short frames are legal on the network: do not raise, return the whole script
    s = bytes.fromhex(hex_)
    assert parse_script_pubkey(s) == ("unknown", s)


@pytest.mark.parametrize("bad", [P2PKH_TX3.hex(), bytearray(P2PKH_TX3), None, [0x76]])
def test_script_keys_rejects_non_bytes(bad):
    with pytest.raises(TypeError):
        parse_script_pubkey(bad)


# ================= hash160_to_address (20-byte hash160 -> P2PKH address) =================
from tx_class import hash160_to_address

# the 7 P2PKH outputs of block 100025 in order; checked against mempool.space (docs/script_sources.md §7)
ADDRS_100025 = [
    "1PFgh1XwSy6ug12kq3SMuTGEYn31SLsW6M", "1KVh1iAp5ErUAmiQ4pL6LdxpKohRRLQNPN",
    "1GTJwYcg5SuAECxEti6afZUwYRx27cuRf7", "1GDbhB8PHCZZCSMCTaEjUAaMLrVfaQt47H",
    "13QY32EsncCDBksCFdiiCc3BUq4XskgcHy", "1MPvvdgP3E9iYEDX3izfjMLUanxeKSsXHs",
    "1EwR3r5PRN7AnYJheqysc8HWpwr7RLeJPN"]


def test_address_block_100025():
    got = [hash160_to_address(p) for r in RAWS for o in Transaction.parse(r).tx_outs
           for t, p in [parse_script_pubkey(o[1])] if t == "p2pkh"]
    assert got == ADDRS_100025


def test_address_genesis():
    # hash160 of the genesis key -> Satoshi's known address
    h = bytes.fromhex("62e907b15cbf27d5425399ebf6f0fb50ebb88f18")
    assert hash160_to_address(h) == "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"


def test_address_leading_zero_bytes():
    # 21 zero bytes (version + 20) -> 21 leading "1"s; the zero middle too
    assert hash160_to_address(bytes(20)) == "1111111111111111111114oLvT2"
    assert hash160_to_address(b"\x00" + H20_TX3[1:]).startswith("11")


def test_address_checksum_reacts_to_one_bit():
    # 1 bit in hash160 -> different tail (checksum), different address
    flipped = bytes([H20_TX3[0] ^ 0x01]) + H20_TX3[1:]
    a, b = hash160_to_address(H20_TX3), hash160_to_address(flipped)
    assert a != b and a[-6:] != b[-6:]


# ================= address_to_hash160 (P2PKH address -> 20 bytes, with checks) =================
from tx_class import address_to_hash160, ALPHABET

GENESIS_ADDR = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
GENESIS_H160 = bytes.fromhex("62e907b15cbf27d5425399ebf6f0fb50ebb88f18")


def test_addr_to_h160_matches_parsed_outputs_100025():
    # address from mempool -> the same 20 bytes that sit in the scriptPubKey of the block's outputs
    h160s = [p for r in RAWS for o in Transaction.parse(r).tx_outs
             for t, p in [parse_script_pubkey(o[1])] if t == "p2pkh"]
    assert [address_to_hash160(a) for a in ADDRS_100025] == h160s


def test_addr_to_h160_genesis_and_zeros():
    assert address_to_hash160(GENESIS_ADDR) == GENESIS_H160
    assert address_to_hash160("1111111111111111111114oLvT2") == bytes(20)


@pytest.mark.parametrize("addr", ADDRS_100025 + [GENESIS_ADDR, "1111111111111111111114oLvT2"])
def test_addr_roundtrip(addr):
    assert hash160_to_address(address_to_hash160(addr)) == addr


def test_addr_any_single_typo_rejected():
    # every position × every other alphabet character -> rejected (the main point of the function)
    a = "13QY32EsncCDBksCFdiiCc3BUq4XskgcHy"
    for pos in range(len(a)):
        for ch in ALPHABET:
            if ch == a[pos]:
                continue
            typo = a[:pos] + ch + a[pos + 1:]
            with pytest.raises(ValueError):
                address_to_hash160(typo)


def test_addr_swap_neighbours_rejected():
    # swapped adjacent characters - a typical human error
    a = GENESIS_ADDR
    for pos in range(len(a) - 1):
        if a[pos] == a[pos + 1]:
            continue
        swapped = a[:pos] + a[pos + 1] + a[pos] + a[pos + 2:]
        with pytest.raises(ValueError):
            address_to_hash160(swapped)


@pytest.mark.parametrize("addr", ["", "1" * 40, "1" * 25])
def test_addr_all_zero_payload_rejected(addr):
    # number 0 -> 25 zero bytes: version 00 is ok, but the checksum is not
    with pytest.raises(ValueError):
        address_to_hash160(addr)


def test_addr_p2sh_version_rejected():
    # a real P2SH address (version 05), its checksum is correct
    with pytest.raises(ValueError):
        address_to_hash160("3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy")


@pytest.mark.parametrize("addr", ["z" * 40, "13QY32EsncCDBksCFdiiCc3BUq4XskgcHyz"])
def test_addr_too_big_rejected(addr):
    # the number does not fit in 25 bytes -> ValueError (not OverflowError)
    with pytest.raises(ValueError):
        address_to_hash160(addr)


@pytest.mark.parametrize("bad_char", ["0", "O", "I", "l", " ", "+", "й"])
def test_addr_non_base58_char_rejected(bad_char):
    a = "13QY32EsncCDBksCFdiiCc3BUq4XskgcHy"
    with pytest.raises(ValueError, match="BASE58"):
        address_to_hash160(a[:5] + bad_char + a[6:])


@pytest.mark.parametrize("addr", ["1" + "13QY32EsncCDBksCFdiiCc3BUq4XskgcHy",
                                  "3QY32EsncCDBksCFdiiCc3BUq4XskgcHy"])
def test_addr_leading_ones_must_match_zero_bytes(addr):
    # an extra or lost leading '1' does not change the number -> only the check that "1" == zero bytes catches it
    with pytest.raises(ValueError):
        address_to_hash160(addr)


# ---------------- SegWit (11-25) ----------------
# coinbase of block 1 of our regtest node (getblock <hash> 2 → tx[0].hex)
REGTEST_CB1_HEX = (
    "020000000001010000000000000000000000000000000000000000000000000000000000000000"
    "ffffffff025100feffffff0200f2052a010000001976a9144317c364ca3ceb526125e68ec28886"
    "079552ee6e88ac0000000000000000266a24aa21a9ede2f61c3f71d1defd3fa999dfa36953755c"
    "690689799962b48bebd836974e8cf90120000000000000000000000000000000000000000000000"
    "000000000000000000000000000"
)
REGTEST_CB1_TXID = "d4e3bf4b87945f308e100a94cd00a7c6b00c874a6d723b2443e34b13a86b67e6"
REGTEST_CB1_WTXID = "26b7ac4aa5c9e5349e1b23dd398f683c10047dc31e210c81634fc3f802030165"


def _segwit_raw(ins, outs, witnesses, locktime=0, version=2, flag=b"\x01"):
    """Hand-assembled SegWit bytes (independent of Transaction.serialize)."""
    def cs(n):  # compact size, only < 253 for the tests
        assert n < 253
        return bytes([n])
    r = version.to_bytes(4, "little") + b"\x00" + flag + cs(len(ins))
    for prev, vout, ss, seq in ins:
        r += prev + vout.to_bytes(4, "little") + cs(len(ss)) + ss + seq.to_bytes(4, "little")
    r += cs(len(outs))
    for amount, spk in outs:
        r += amount.to_bytes(8, "little") + cs(len(spk)) + spk
    for stack in witnesses:
        r += cs(len(stack))
        for item in stack:
            r += cs(len(item)) + item
    return r + locktime.to_bytes(4, "little")


def _wtxid(raw: bytes) -> str:
    return display(sha256d(raw))


def test_segwit_regtest_coinbase_txid_matches_node():
    tx = Transaction.from_hex(REGTEST_CB1_HEX)
    assert display(tx.txid) == REGTEST_CB1_TXID


def test_segwit_regtest_coinbase_fields():
    tx = Transaction.from_hex(REGTEST_CB1_HEX)
    assert tx.version == 2
    assert tx.tx_ins == [[ZERO32, FF4, bytes.fromhex("5100"), 0xfffffffe]]
    assert [o[0] for o in tx.tx_outs] == [50 * 10**8, 0]
    assert tx.tx_outs[1][1].startswith(bytes.fromhex("6a24aa21a9ed"))
    assert tx.witnesses == [[bytes(32)]]
    assert tx.locktime == 0


def test_segwit_regtest_coinbase_wtxid_is_hash_of_raw():
    # wtxid = hash including witness = hash of the raw bytes; txid excludes it
    raw = bytes.fromhex(REGTEST_CB1_HEX)
    assert _wtxid(raw) == REGTEST_CB1_WTXID
    assert REGTEST_CB1_WTXID != REGTEST_CB1_TXID


def test_segwit_serialize_drops_marker_flag_witness():
    raw = bytes.fromhex(REGTEST_CB1_HEX)
    tx = Transaction.parse(raw)
    legacy = tx.serialize()
    assert len(legacy) == len(raw) - 2 - (1 + 1 + 32)     # marker+flag, K, L, 32 bytes
    assert Transaction.parse(legacy).witnesses == []      # legacy form is read as legacy


SIG71, PUB33 = b"\x30" * 71, b"\x02" + b"\x11" * 32
SIG72, PUB33B = b"\x30" * 72, b"\x03" + b"\x22" * 32
THREE_INS = [[sha256d(b"a"), 0, b"", FF4],
             [sha256d(b"b"), 5, b"\x51", FF4],               # "old" input: signature in scriptSig
             [sha256d(b"c"), 1, b"", 0xfffffffd]]
TWO_OUTS = [[1000, b"\x00\x14" + b"\x33" * 20], [2000, b"\x76\xa9\x14" + b"\x44" * 20 + b"\x88\xac"]]
WIT3 = [[SIG71, PUB33], [], [SIG72, PUB33B]]


def test_segwit_multi_input_witness_per_input():
    tx = Transaction.parse(_segwit_raw(THREE_INS, TWO_OUTS, WIT3, locktime=777))
    assert tx.witnesses == WIT3
    assert tx.tx_ins == THREE_INS
    assert tx.tx_outs == TWO_OUTS
    assert tx.locktime == 777


def test_segwit_txid_ignores_witness_content():
    a = Transaction.parse(_segwit_raw(THREE_INS, TWO_OUTS, WIT3))
    b = Transaction.parse(_segwit_raw(THREE_INS, TWO_OUTS, [[SIG72, PUB33], [], [b"\x01"]]))
    assert a.txid == b.txid                                # signature changed — txid is the same


def test_segwit_txid_equals_legacy_with_same_ins_outs():
    seg = Transaction.parse(_segwit_raw(THREE_INS, TWO_OUTS, WIT3, version=2))
    leg = Transaction(2, [list(i) for i in THREE_INS], [list(o) for o in TWO_OUTS], 0)
    assert seg.txid == leg.txid


def test_segwit_item_longer_than_252_bytes():
    big = b"\xab" * 300                                    # compact size fd 2c 01
    raw = (_segwit_raw(THREE_INS[:1], TWO_OUTS[:1], [[]])[:-5]   # without K=0 and locktime
           + b"\x01" + b"\xfd" + (300).to_bytes(2, "little") + big + bytes(4))
    tx = Transaction.parse(raw)
    assert tx.witnesses == [[big]]


def test_segwit_bad_flag_rejected():
    with pytest.raises(ValueError):
        Transaction.parse(_segwit_raw(THREE_INS, TWO_OUTS, WIT3, flag=b"\x02"))


def test_segwit_truncated_after_marker_is_valueerror():
    with pytest.raises(ValueError):                        # not IndexError
        Transaction.parse((2).to_bytes(4, "little") + b"\x00")


@pytest.mark.parametrize("cut", [1, 5, 40, 80])
def test_segwit_truncated_inside_witness_rejected(cut):
    raw = _segwit_raw(THREE_INS, TWO_OUTS, WIT3)
    with pytest.raises(ValueError):
        Transaction.parse(raw[:-(4 + cut)] + bytes(4))


def test_segwit_missing_witness_section_rejected():
    # flag is set but there is no witness: K of the first input would be read from locktime
    raw = _segwit_raw(THREE_INS[:1], TWO_OUTS, [[]])
    raw_no_wit = raw[:-5] + bytes(4)
    with pytest.raises(ValueError):
        Transaction.parse(raw_no_wit)


def test_segwit_trailing_bytes_rejected():
    with pytest.raises(ValueError):
        Transaction.parse(_segwit_raw(THREE_INS, TWO_OUTS, WIT3) + b"\x00")


def test_legacy_has_empty_witnesses():
    for raw in RAWS:
        assert Transaction.parse(raw).witnesses == []


def test_default_witnesses_not_shared():
    a = make_tx()
    b = make_tx()
    a.witnesses.append([b"x"])
    assert b.witnesses == []
