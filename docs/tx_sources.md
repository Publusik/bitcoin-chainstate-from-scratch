# Bitcoin transaction structure (legacy): notes on primary sources

Sources (abbreviations): **LMAB** = learnmeabitcoin.com/technical/transaction/ and subpages (`transaction/`, `transaction/input/` + `txid/` `vout/` `scriptsig/` `sequence/`, `transaction/output/` + `scriptpubkey/`, `transaction/locktime/`, `transaction/fee/`, `general/compact-size/`, `mining/coinbase-transaction/`), web.archive.org snapshots of 2024-03-07 (pages dated with the author's date 2023-10..2024-02); **PB** = Programming Bitcoin, ch. 5 (Song), `ch05.asciidoc` + `code-ch05/tx.py`, `answers.py`, `helper.py` from github.com/jimmysong/programmingbitcoin; **DEV** = developer.bitcoin.org/reference/transactions.html (Raw Transaction Format, TxIn, Outpoint, TxOut, Coinbase Input, CompactSize); **CORE** = bitcoin/bitcoin `src/primitives/transaction.h` (master at the time of reading) + one line from `src/kernel/chainparams.cpp`; **BIP34** = bips/bip-0034.mediawiki.
LMAB returns 403 to bots, so the text was taken from a web.archive.org snapshot (addresses via `.../web/<ts>id_/...`). Quotes are verbatim, explanations are mine (marked "mine"). Not read: see the last section.

Notation convention: **[raw]** = raw bytes (as they sit in the serialization / natural / internal byte order); **[explorer]** = the explorer's view (reverse / RPC byte order). `display(raw) = raw[::-1].hex()`. Reversal = order of WHOLE bytes. Hash: `sha256d(b: bytes) -> bytes`. All numbers in tx fields, except the varint prefix, are little-endian.

## 0. Terminology table

| Concept | LMAB | PB | DEV | CORE |
|---|---|---|---|---|
| transaction hash | TXID = HASH256 of the data (legacy: all of it) | `hash256(serialize())`; `Tx.id()` = hex of the hash | TXID = SHA256(SHA256()) of the raw format | `Txid hash`, `GetHash()`; with witness: `Wtxid`, `GetWitnessHash()` |
| reference to an output | **outpoint** = TXID:VOUT | the pair `prev_tx` + `prev_index` (the word outpoint is not in the chapter) | **outpoint** (hash + index), 36 bytes | `COutPoint` {`Txid hash`, `uint32_t n`} |
| output number | **VOUT** | previous transaction index / `prev_index` | `index` (outpoint) | `n` |
| bytes of prev txid in the serialization | "natural byte order" | "little-endian" (see confusion 2 for the code) | "internal byte order" | `Txid` (order not explicitly described in this file) |
| input script (unlocking) | **ScriptSig**, "unlocking code" | ScriptSig / `script_sig` | **signature script** (`script bytes` = length) | `scriptSig` |
| output script (locking) | **ScriptPubKey**, "locking code" | ScriptPubKey / `script_pubkey` | **pubkey script** (`pk_script`) | `scriptPubKey` |
| output amount | Amount | amount | value | `nValue` (`CAmount`) |
| variable-length integer | **Compact Size** (not VarInt!) | **varint** (`read_varint`, `encode_varint`) | **compactSize uint**; calls "var_int/varInt" risky | not defined in this file (see "not read") |
| number of inputs / outputs | Input Count / Output Count | number of inputs as a varint | `tx_in count` / `tx_out count` | size of the `vector` (`vin`, `vout`) |
| sequencing field | Sequence | sequence | sequence | `nSequence` |
| lock time/height | Locktime | locktime | `lock_time` | `nLockTime` |

Terminology confusions:
1. **varint / compact size / VarInt.** Three different names for one format in a transaction, plus a really different format. LMAB: "I used to think a compact size field was called a VarInt (Variable Integer). They both encode variable-length integers in a compact form, but they actually have different structures". LMAB: "VarInt – You keep reading bytes until the first bit is not set, then combine those bytes together to calculate the integer. You'll find VarInts in the LevelDB Chainstate database." DEV: "Bitcoin Core code and this document refers to these variable length integers as compactSize. Many other documents refer to them as var_int or varInt, but this risks conflation with other variable-length integer encodings—such as the CVarInt class used in Bitcoin Core for serializing data to disk." PB uses varint for exactly the compactSize format (0xfd/0xfe/0xff). In sum: PB "varint" = DEV/LMAB "compactSize" (what we need); the real VarInt (Core, LevelDB) is not needed by us.
2. **Byte order of prev txid: words vs code.** PB: "Note that the previous transaction ID is 32 bytes and that the previous transaction index is 4 bytes. Both are in little-endian." But prev txid is not a number, it is a hash (natural in LMAB, internal in DEV). Worse: in PB `TxIn.parse` does `prev_tx = s.read(32)[::-1]` (answers.py), `serialize` does `self.prev_tx[::-1]`, and `Tx.hash()` = `hash256(self.serialize())[::-1]`. That is, **in PB's objects `prev_tx` and `hash()` are already stored as [explorer]**, while our convention (everything is [raw] in code) is the opposite. The PB comment `# <4> The hash is the hash256 of the serialization in little-endian.` describes the result after the `[::-1]`.
3. **Version: signed or not.** DEV: `version int32_t` "(note, this is signed)"; CORE: `const uint32_t version;`. In practice the values are 1 and 2, there is no difference; my note: for a parser, read 4 bytes LE and do not complicate the interpretation.
4. **Locktime threshold: two numbers on one site.** LMAB `transaction/`: "Less than or equal to 500000 = Block Height / More than 500000 = Unix Time". LMAB `transaction/locktime/`: "<=499999999 Transaction cannot be mined until after a specific height. >=500000000 ... specific time." The second is correct (mine: the threshold is 500 million, as on the locktime page itself and in Core; the `transaction/` page has a typo). DEV refers these rules to the "locktime parsing rules", not read.
5. **From which block BIP-34 applies: 227,836 or 227,931.** LMAB (coinbase): "Height: 227,836+ (BIP 34)"; DEV: "Most (but not all) blocks prior to block height 227,836 used block version 1". BIP34: "Block number 227,835 (timestamp 2013-03-24 15:49:13 GMT) was the last version 1 block." CORE chainparams (mainnet): `consensus.BIP34Height = 227931;`. My explanations: 227,836 is the first v2 block (from it miners were required/started to put the height in, the 75%/95% rule was being reached), 227931 is the height from which Core STRICTLY checks that the coinbase contains the height. For block 100025 either number means "there is no height in the scriptSig".
6. **What "version 1 vs 2" means.** LMAB: "Version 1: Basic transaction (2009-current) / Version 2: BIP 68: Relative Locktime (2015-current)"; PB: "the transaction version is generally 1, but there are cases where it can be 2 (transactions using an opcode called OP_CHECKSEQUENCEVERIFY as defined in BIP0112 require use of version > 1)"; CORE: `CURRENT_VERSION{2}`. In our block 100025 version = 1 everywhere.

## 1. Why (the link to the merkle tree)

DEV: "It is this form of a transaction which is SHA256(SHA256()) hashed to create the TXID and, ultimately, the merkle root of a block containing the transaction—making the transaction format part of the consensus rules."
LMAB (txid): "A TXID is created by hashing the transaction data. More precisely, it's created by putting specific parts of the transaction data through the SHA256 hash function, then putting the result through the SHA256 again (this double-SHA256 hashing is referred to as HASH256)."
LMAB: "For legacy transactions you HASH256 all of the transaction data."
LMAB: "The TXIDs you see on blockchain explorers are actually in reverse byte order. This is just a quirk of bitcoin."

The link to what we covered (mine): `leaf = sha256d(raw_tx_bytes)` **[raw]** = the very leaf of the merkle tree (see the notes in `merkle_sources.md`); `txid_display = leaf[::-1].hex()` **[explorer]**. To get the leaf, ALL bytes of the tx are needed, so the parser must cover the bytes exactly (the sum of field lengths = the length of raw), otherwise the txid will not match. This is the parser check: cut the bytes by fields, concatenate, compare.

## 2. Fields in order

CORE (comment in code), verbatim:
> Basic transaction serialization format:
> - uint32_t version
> - std::vector<CTxIn> vin
> - std::vector<CTxOut> vout
> - uint32_t nLockTime

DEV (top level): version 4 bytes, `tx_in count` compactSize, `tx_in` repeated, `tx_out count` compactSize, `tx_out` repeated, `lock_time` 4 bytes.

| # | field | size | order / format | note (source) |
|---|---|---|---|---|
| 1 | version | 4 | LE integer | LMAB: "Used to enable new features." |
| 2 | input count | 1/3/5/9 | compact size | item 3 |
| 3 | for each input: prev txid | 32 | **[raw]** (natural/internal) | LMAB: "The TXID of the transaction containing the output you want to spend." |
| 4 | vout | 4 | LE integer | LMAB: "The index number of the output you want to spend." |
| 5 | scriptSig length | 1/3/5/9 | compact size | LMAB: "The size in bytes of the upcoming ScriptSig." DEV: "Maximum is 10,000 bytes." |
| 6 | scriptSig | length | Script bytes | LMAB: "The unlocking code for the output you want to spend." |
| 7 | sequence | 4 | LE | LMAB: "Set whether the transaction can be replaced or when it can be mined." DEV: "Default for Bitcoin Core and almost all other programs is 0xffffffff." |
| 8 | output count | 1/3/5/9 | compact size | |
| 9 | for each output: amount | 8 | LE integer, **satoshis** | LMAB: "The value of the output in satoshis." (1 sat = 1e-8 BTC) |
| 10 | scriptPubKey length | 1/3/5/9 | compact size | |
| 11 | scriptPubKey | length | Script bytes | LMAB: "The locking code for this output." |
| 12 | locktime | 4 | LE | LMAB: "Set a time or height after which the transaction can be mined." |

Items 3 to 7 repeat for each input, 9 to 11 for each output (LMAB: "This structure repeats for every input." / "...for every output."). PB on variable length: "A variable-length field requires us to define exactly how long the field will be, which is why the field is preceded by a varint telling us how long it is."
PB on the size of the amount: "This number is greater than 2^32^ (4.3 billion or so) and is thus stored in 64 bits, or 8 bytes. The amount is serialized in little-endian."
Locktime: LMAB (locktime): "For the locktime field to be enabled, at least one of the sequence values on the inputs must be set to 0xfffffffe or below. If all of the inputs' sequence values are set to the maximum value of 0xffffffff, the transaction is considered "final" and the locktime feature is disabled." CORE: `SEQUENCE_FINAL{0xffffffff}`, "Setting nSequence to this value for every input in a transaction disables nLockTime/IsFinalTx()."

**SegWit (one paragraph, out of scope).** CORE: "Extended transaction serialization format: uint32_t version; unsigned char dummy = 0x00; unsigned char flags (!= 0); vin; vout; if (flags & 1): CScriptWitness scriptWitness; uint32_t nLockTime". LMAB: "Marker: Used to indicate a segwit transaction. Must be 00. Flag: Used to indicate a segwit transaction. Must be 01 or greater." and "For segwit transactions you HASH256 all of the transaction data except the marker, flag, witness fields." That is, `00 01` appears after version, the witness for each input goes at the end before locktime, and the **txid is computed without them** (the witness variant is the wtxid). An old parser seeing `00 01` will read "0 inputs"; LMAB: "Older Bitcoin software ... will interpret these marker and flag bytes as indicating that the transaction has 0 inputs and 1 output". Block 100025 (2010) has no SegWit.

## 3. Varint / compact size

DEV, table:
> >= 0 && <= 252: 1 byte, uint8_t
> >= 253 && <= 0xffff: 3 bytes, 0xfd followed by the number as uint16_t
> >= 0x10000 && <= 0xffffffff: 5 bytes, 0xfe followed by the number as uint32_t
> >= 0x100000000 && <= 0xffffffffffffffff: 9 bytes, 0xff followed by the number as uint64_t

DEV: "For example, the number 515 is encoded as 0xfd0302." (mine: 515 = 0x0203, LE bytes 03 02).
LMAB: "The first byte indicates which bytes encode the integer: <=FC This byte (0 - 252); FD The next two bytes (253 - 65535); FE The next four bytes (65536 - 4294967295); FF The next eight bytes (4294967296 - 18446744073709551615). Note: Bytes encoding the integer are in little endian."
PB (in the text): "If the number is below 253, encode that number as a single byte (e.g., 100 -> `0x64`). If the number is between 253 and 2^16^ – 1, start with the 253 byte (`fd`) and then encode the number in 2 bytes in little-endian (e.g., 255 -> `0xfdff00`, 555 -> `0xfd2b02`)." PB's `read_varint` code: `i = s.read(1)[0]`, then `0xfd` reads 2, `0xfe` reads 4, `0xff` reads 8 bytes via `little_endian_to_int`, otherwise `i`.
Boundary-value trap (LMAB, example): "3454605a6e24181a6061574720e93a79689865e7952c56c330ebcb98fa95e936 – This transaction has 254 outputs. Whilst a single byte can hold the number 254 in normal circumstances, when using a compact size field the maximum single-byte value is 252. So in this instance the FD prefix was used and the number 254 was encoded in the next 2 bytes instead, resulting in a compact size field of FDFE00". Boundaries: 252 (`fc`) is one byte, 253 is already `fd fd 00`.
LMAB on non-canonical encoding: "You can actually use the FF prefix and then use the next 8 bytes of 0000000000000001 to indicate a value of 1. It would be a waste of space, but it would still be as valid as if you just used the single byte 01." (mine: a parser that restores bytes from parsed numbers must preserve the original length; it is simpler to slice by offsets.)
Where varints occur (mine): input count, scriptSig length, output count, scriptPubKey length. They do not occur in: version, vout, sequence, amount, locktime (fixed).

## 4. Outpoint: what an input refers to

DEV: "Each non-coinbase input spends an outpoint from a previous transaction." and "Because a single transaction can include multiple outputs, the outpoint structure includes both a TXID and an output index number to refer to specific output."
DEV (outpoint): hash 32 bytes: "The TXID of the transaction holding the output to spend. The TXID is a hash provided here in internal byte order."; index 4 bytes: "The output index number of the specific output to spend from the transaction. The first output is 0x00000000."
LMAB: "This combination of a TXID:VOUT is referred to as an outpoint, which makes for a unique identifier for each individual batch of bitcoins inside the blockchain." and "The first output of a transaction is at index number 0."
CORE: `class COutPoint { Txid hash; uint32_t n; ... SERIALIZE_METHODS(COutPoint, obj) { READWRITE(obj.hash, obj.n); } }`, i.e. the outpoint is exactly 36 bytes in a row (32 + 4), `CTxIn` = `prevout, scriptSig, nSequence`.

**Why an input has no amount.**
PB: "First, the amount of each input is not specified. We have no idea how much is being spent unless we look it up in the blockchain for the transaction(s) that we're spending."
LMAB: "Input Amounts. The inputs in raw transaction data do not actually contain the value of the output being spent. To find its value you need to go back to the transaction that created the output."
My explanations: an input carries only a pointer (txid, vout) + proof of the right to spend (scriptSig). The amount lives in the parent output (`nValue`), where it is fixed once, and it cannot be duplicated in the input (one could lie). The node takes it from the set of unspent outputs. PB (the UTXO Set sidebar): "Full nodes on the network must keep track of the UTXO set, and keeping the UTXO set indexed makes validating new transactions much faster."; LMAB: "A transaction can only spend previously unspent outputs, and once an output has been spent it cannot be spent again." LMAB also: "When you spend an output in a transaction you have to use up the entire amount of the output; you can't just open up an output and only spend some of the bitcoins" (hence "change").

## 5. Coinbase input

DEV: "The first transaction in a block, called the coinbase transaction, must have exactly one input, called a coinbase."
Fields (DEV): "hash (null) 32 bytes: A 32-byte null, as a coinbase has no previous outpoint."; "index (UINT32_MAX) 4 bytes: 0xffffffff, as a coinbase has no previous outpoint."; "script bytes ... up to a maximum of 100 bytes"; "coinbase script ... Arbitrary data not exceeding 100 bytes minus the (4) height bytes. Miners commonly place an extra nonce in this field to update the block header merkle root during hashing."
LMAB: "The TXID must be all zeros. The VOUT must be set to the maximum value." and "Miners are free to put custom data in the ScriptSig field. Seeing as they do not need to actually unlock anything, they usually use this field for their own miner "tag" (to identify who mined the block), or sometimes for some sort of message."
CORE: `static constexpr uint32_t NULL_INDEX = std::numeric_limits<uint32_t>::max();`, `bool IsNull() const { return (hash.IsNull() && n == NULL_INDEX); }`, and the coinbase-transaction test:
```cpp
bool IsCoinBase() const
{
    return (vin.size() == 1 && vin[0].prevout.IsNull());
}
```
**BIP-34 (height).** BIP34: "Add height as the first item in the coinbase transaction's scriptSig, and increase block version to 2. The format of the height is "minimally encoded serialized CScript" -- first byte is number of bytes in the number (will be 0x03 on main net ...), following bytes are little-endian representation of the number". DEV: "Most (but not all) blocks prior to block height 227,836 used block version 1 which did not require the height parameter to be prefixed to the coinbase script. The block height parameter is now required." LMAB: "Height in Coinbase: Height: 227,836+ (BIP 34)" and "The reason for including the height in the coinbase transaction is to prevent duplicate TXIDs." On the dates: see confusion 5.
**BIP-34 does not apply to block 100025**, so the coinbase scriptSig there is arbitrary miner data (LMAB on early blocks: "Height: 0 to 227,835 ... The miner was free to put any data they like in the ScriptSig (because there is nothing to be unlocked)."). Mine: looking for the height 100025 = 0x0186B9 here is pointless; it is not there.
The reward (LMAB): "The total value of the outputs must not be greater than the sum of the block reward (block subsidy + transaction fees)." LMAB example, block 150007: "The block subsidy was 5000000000 sats (50 BTC). The other 350000 sats was the fees collected from the other 10 transactions included in the block".
A coinbase has NO previous output, so it has no "sum of inputs" and the notion of a fee does not apply to it in the same sense; the reward goes into its outputs.

## 6. Fee

PB: "The transaction fee is simply the sum of the inputs minus the sum of the outputs. This difference is what the miner gets to keep. As inputs don't have an amount field, we have to look up the amount." and "for any non-coinbase transactions ..., the sum of the inputs has to be greater than or equal to the sum of the outputs." and "Note that the transaction fee is not specified anywhere!"
LMAB (fee): "A transaction fee is the remainder of a transaction. If you add up all the input values and subtract all the output values, the amount left over is the fee." and "As you can see there's no designated "fee" output or anything like that. The fee is just the amount of coins that you do not use up in the transaction."
LMAB (output): "Any leftover amount of bitcoins that do not get locked up in outputs will be classed as the transaction fee and will be collected by a miner." LMAB warning: "Be careful, as any amount of satoshis left over in a transaction will be taken as the fee."
PB code (answers.py, exercise 6) sums `tx_in.value()` (a request for the parent to the network via `TxFetcher`) minus `tx_out.amount`; meanwhile `TxFetcher` checks that the hash of the downloaded parent tx matches the requested id (PB: "We check that the ID is what we expect it to be.").
**It cannot be computed from a single transaction** (mine): the raw data contains only the OUTPUT amounts. The input amounts live in the parents; to get them you need the hex of each parent tx (one per unique prev txid) and take `outputs[vout].amount` from each. Parent correctness check: `sha256d(parent_raw)[::-1].hex() == prev_txid_display`.

## 7. Example on real data: block 100025

Block 100025, 5 transactions (txid [explorer] from `tests/data/merkle_small_block.json`), raw hex in `tests/data/tx_100025.json` (hex source: blockstream.info API). The check `sha256d(raw)[::-1].hex() == txid` passed for all 5. Raw sizes: tx0 coinbase 134 B; tx1 259 B (1 input, 2 outputs); tx2 258 B (1/2); tx3 224 B (1/1); tx4 257 B (1/2). All version 1, locktime 0.

## 8. Answer key (not for the learner)

The breakdown was checked by a script (concatenation of the pieces == raw, sum of lengths == length, sha256d == txid). The script is not part of this repo.

### 8.1 Non-coinbase: tx3, txid `ae1933ba2b7dc9702c96b99fb00f1df1392d9dea998a24b88d61974e8da8d2ab` (224 bytes, 1 input, 1 output)

| offset | bytes (hex) | field | value |
|---|---|---|---|
| 0..4 | `01000000` | version | 1 |
| 4 | `01` | input count | 1 |
| 5..37 | `c46e239ab7d28e2c019b6d66ad8fae98a56ef1f21aeecb94d1b1718186f05963` | prev txid **[raw]** | in [explorer]: `6359f0868171b1d194cbee1af2f16ea598ae8fad666d9b012c8ed2b79a236ec4` |
| 37..41 | `00000000` | vout | 0 (the first output of the parent) |
| 41 | `8b` | scriptSig length | 139 |
| 42..181 | `48` `3045022100ac593d807983e0b6e0566ad2937265391958f63b721f306ed579ba2fa0c8eef6022004f71896ddbfb9d8653e643203403ebe5559be9c5ebe47cd5ab73bb6bf88858b01` `41` `049ffef12f41d8ff71c0df70c8e937cc11dbd4d616f488f2dd025da21e6bd296bb1b2635a5f884d6726d32c79d6d8d4703875b328de2a567e5b4b04baee5389693` | scriptSig | `48` = push 72 bytes (71-byte DER signature + `01` SIGHASH_ALL), `41` = push 65 bytes (uncompressed pubkey, starts with `04`). 1+72+1+65 = 139 |
| 181..185 | `ffffffff` | sequence | 0xffffffff (final) |
| 185 | `01` | output count | 1 |
| 186..194 | `40420f0000000000` | amount | 0x0f4240 = **1 000 000 satoshis = 0.01 BTC** |
| 194 | `19` | scriptPubKey length | 25 |
| 195..220 | `76a9141a63b9abce33453ff15dc58070021d5ff978111a88ac` | scriptPubKey | P2PKH: `76` OP_DUP `a9` OP_HASH160 `14` push 20 bytes `1a63b9abce33453ff15dc58070021d5ff978111a` `88` OP_EQUALVERIFY `ac` OP_CHECKSIG |
| 220..224 | `00000000` | locktime | 0 |

Sum of lengths: 4+1+32+4+1+139+4+1+8+1+25+4 = 224. Correct.

Parent (in [explorer] `6359f086...6ec4`, 257 bytes, downloaded separately, `sha256d(parent)[::-1].hex()` matched): 1 input, **2 outputs**: out0 = `40420f0000000000` = 1 000 000 sat (0.01 BTC) with script `76a914b0dcbf97eabf4404e31d952477ce822dadbe7e1088ac`; out1 = `c060d21100000000` = 299 000 000 sat (2.99 BTC) with script `76a9146b1281eec25ab4e1e0793ff4e08ab1abb3409cd988ac`. Our input refers to vout = 0, i.e. the output of 1 000 000 sat.

**Fee of tx3:** inputs = 1 000 000 sat (parent.out0), outputs = 1 000 000 sat, fee = **0 satoshis**. (Cross-check: the blockstream API returns `fee: 0` for tx3.) Lesson: a fee can be zero (such txs were mined in 2010), and one cannot learn this without the parent: tx3 alone shows only "output 1 000 000", and what was on the input is not visible.

### 8.2 Coinbase: tx0, txid `48f87a0cd2f4d2e127b331bf13eb690c77e1e3814e4df4920a10ae8209e3d737` (134 bytes, 1 input, 1 output)

| offset | bytes (hex) | field | value |
|---|---|---|---|
| 0..4 | `01000000` | version | 1 |
| 4 | `01` | input count | 1 |
| 5..37 | 32 times `00` | prev txid [raw] = [explorer] | zeros (reversing zeros changes nothing) |
| 37..41 | `ffffffff` | vout | 4294967295 (UINT32_MAX) |
| 41 | `07` | scriptSig length | 7 |
| 42..49 | `044c86041b013d` | scriptSig (coinbase) | `04` push 4 bytes `4c86041b`, then `01` push 1 byte `3d` |
| 49..53 | `ffffffff` | sequence | 0xffffffff |
| 53 | `01` | output count | 1 |
| 54..62 | `00f2052a01000000` | amount | 0x012a05f200 = **5 000 000 000 satoshis = 50 BTC** (exactly the subsidy) |
| 62 | `43` | scriptPubKey length | 67 |
| 63..130 | `41041da53329d6ec8b8a345ce65bbb7e55a84a8539f9f0abbf931ee277b19e78f26337f0fc36fd6782ebf3886b870db8392f3427ee48efdc62f94ff3766bd3ef3dbfac` | scriptPubKey | P2PK: `41` push 65 bytes (pubkey `04...`), `ac` OP_CHECKSIG |
| 130..134 | `00000000` | locktime | 0 |

Sum of lengths: 4+1+32+4+1+7+4+1+8+1+67+4 = 134. Correct.
Analysis of the coinbase scriptSig (my observations): there is no block height (BIP-34 does not apply, 100025 is before 227,836). The four bytes `4c86041b` coincide with the **bits** field of this block's header (`header_raw_hex` in `merkle_small_block.json` contains `...4c86041b...`, i.e. nBits = 0x1b04864c; early miners commonly put bits into the coinbase), `3d` = 61, looks like an extranonce. A payout of exactly 50 BTC means the miner took only the subsidy and claimed no fees (consistent with tx3 = 0; nothing follows about the other txs of the block from their raw data alone).

## What was NOT read

- LMAB: the subpages `transaction/input/scriptsig/`, `.../sequence/`, `.../output/scriptpubkey/` were loaded but only skimmed (the content on scripts and RBF/BIP-68 is out of scope); `transaction/size/`, `transaction/wtxid/`, `transaction/witness/`, `transaction/utxo/`, everything about Script/P2PKH/P2PK; the site's dynamic tools (Transaction Splitter) were not run. The pages `.../txid/` and `.../vout/` at addresses without `input/` are absent from the archive (on the site they live under `transaction/input/`). Screenshots were not viewed (formulas/diagrams in text only).
- PB: ch. 5 was read in the relevant places (Version, Inputs, Outputs, Locktime, Fee); not read: the chapters on Script (ch. 6), signature verification (ch. 7), SegWit (ch. 13), the chapter on blocks/coinbase (`chapter_blocks`, ch. 9; PB promises a coinbase breakdown there). `code-ch05/tx.py` is a skeleton with `NotImplementedError`; solutions were taken from `answers.py` and `helper.py`, `TxFetcher` was not read. The book's pictures were not viewed.
- DEV: only the Raw Transaction Format section was read in full (TxIn, Outpoint, TxOut, Coinbase Input, CompactSize). Neighbouring sections (Locktime and Sequence Number, Signature Hash Types, SegWit mentions), "locktime parsing rules" not read.
- CORE: read `transaction.h` (structures, format comment, `IsCoinBase`). Not read: `serialize.h` (how exactly `vector` encodes the length via CompactSize), `transaction.cpp` (the `Txid` computation), `consensus/tx_check.cpp` (checks of input/output sums and coinbase size), `validation.cpp`. The `BIP34Height` value was taken as one line from `kernel/chainparams.cpp`, the rest of the file was not read.
- BIP34: read the Specification/Result section; not read Motivation and the discussion, BIP-141/144 (SegWit serialization) in full, BIP-68/112.
- Not checked: behaviour for a coinbase with version >1, the "bad-cb-length" rules (2..100 bytes) in Core code, duplicate coinbase txids (BIP-30).
