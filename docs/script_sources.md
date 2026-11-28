# ScriptPubKey and addresses (legacy P2PK / P2PKH): notes on primary sources

Sources: **LMAB** = learnmeabitcoin.com/technical/ (`transaction/output/scriptpubkey/`, `script/`, `script/p2pk/`, `script/p2pkh/`, `keys/public-key/`, `keys/address/`, `keys/base58/`); **PB** = Programming Bitcoin (Song), github.com/jimmysong/programmingbitcoin, master branch: `ch06.asciidoc`, `code-ch06/script.py`, `code-ch06/op.py`, `code-ch06/answers.py`, `ch04.asciidoc`, `code-ch04/helper.py`; **DEV** = developer.bitcoin.org `devguide/transactions.html` (P2PKH Script Validation, Standard Transactions) and `reference/transactions.html` (OpCodes, Address Conversion, Raw Transaction Format).
LMAB returns 403 to bots (WebFetch), so the text was taken from web.archive.org (`.../web/<ts>id_/...`). Snapshot dates (ts): scriptpubkey 2025-12-08, script 2025-11-14, p2pk 2026-01-13, p2pkh 2026-02-08, public-key 2026-05-19, address 2026-01-10, base58 2025-12-31. Page author dates: 05 Aug 2025 (scriptpubkey, p2pk, p2pkh, address), 27 Aug 2025 (script), 11 Aug 2025 (public-key), 31 May 2025 (base58). PB and DEV were read directly on 2026-11-13 (raw.githubusercontent.com, developer.bitcoin.org).
Quotes in quotation marks are verbatim, the rest is my paraphrase. "(mine)" = my inference/calculation, not stated explicitly in the source.

## 1. scriptPubKey, scriptSig, Script

| Term | LMAB | PB | DEV |
|---|---|---|---|
| scriptPubKey | "The ScriptPubKey is the locking code for an output." Consists of Script | "locking script", the ScriptPubKey field; "lockbox" | "pubkey script or scriptPubKey" ("instructions which allow anyone to spend that output if they can prove they control the private key") |
| scriptSig | ScriptSig, unlocking script; "Legacy locking scripts such as P2PK, P2PKH, P2MS, and P2SH get unlocked by the ScriptSig" (the newer P2WPKH/P2WSH/P2TR are unlocked via the Witness) | "unlocking of the lockbox is done in the ScriptSig field" | "signature script ... Signature scripts are also called scriptSigs" |
| Script | "a mini programming language"; consists of "Opcodes" and "Data" | "stack-based language similar to Forth"; no loops, not Turing complete; commands are of two kinds: elements (data) and operations | "Forth-like stack-based language deliberately designed to be stateless and not Turing complete" |
| Origin of the name | "called a ScriptPubKey because it contains Script, and it usually locks an output to someone's public key" ... "a bit of a misnomer" | ScriptPubKey is so named because in p2pk it holds the pubkey; ScriptSig because it holds the DER signature | not explained |
| Execution order | "The unlocking script goes first." (scriptSig, then scriptPubKey) | "commands from the ScriptSig go on top of all the commands from the ScriptPubKey" (i.e. they are executed first) | "starting with Bob's signature script and continuing to the end of Alice's pubkey script" |

How Script is encoded in bytes:

| Fact | Source |
|---|---|
| A script is a sequence of bytes; each byte is either an opcode or (0x01..0x4b) "push the next N bytes of data". LMAB: "The OP_PUSHBYTES_X opcodes (0x01 to 0x4b) are used to push up to 75 bytes on to the stack"; "Just replace the X with the number of upcoming bytes you want pushed" | LMAB `script/` |
| PB: "If the byte is between `0x01` and `0x4b` (whose value we call n), we read the next n bytes as an element. Otherwise, the byte represents an operation". In the code of `Script.parse`: `if current_byte >= 1 and current_byte <= 75: cmds.append(s.read(n))`; 76 = OP_PUSHDATA1 (length in 1 byte), 77 = OP_PUSHDATA2 (2 bytes little-endian), otherwise an opcode (int) | PB ch06 + `code-ch06/script.py` |
| For 76..255 bytes: OP_PUSHDATA1 (0x4c) + 1 length byte; 256..: OP_PUSHDATA2 (0x4d) + 2 bytes LE; OP_PUSHDATA4 (0x4e) + 4 bytes LE (LMAB: "pretty useless, because data pushes in Bitcoin scripts are limited to 520 bytes") | LMAB `script/`; PB ch06 (elements 1..520 bytes) |
| DEV: "Various data pushing opcodes from 0x00 to 0x4e (1-78). These aren't typically shown in examples, but they must be used to push signatures and public keys onto the stack." | DEV reference |
| 0x00 = OP_0; 0x51..0x60 = OP_1..OP_16 (they push the number onto the stack themselves, no separate push needed). Do not confuse: OP_1 = 0x51, not 0x01 | LMAB `script/`; PB (0x00 OP_0, 0x51 OP_1, 0x60 OP_16); DEV (0x51, 0x52-0x60) |
| Differing names: LMAB "OP_PUSHBYTES_N" (also used in explorer output), PB "element", DEV "data pushing opcodes" | terminology discrepancy |

The opcodes we need:

| hex | name | what it does | source |
|---|---|---|---|
| 0x76 | OP_DUP | copies the top stack item and pushes the copy on top | DEV: "pushes a copy of the topmost stack item on to the stack"; PB: "duplicate the top element" (code: `stack.append(stack[-1])`, 118 = 0x76); LMAB: code in the table, behaviour not described |
| 0xa9 | OP_HASH160 | pops the top item, pushes RIPEMD160(SHA256(x)) | DEV: "consumes the topmost item ... computes the RIPEMD160(SHA256()) hash ... and pushes that hash"; PB: "does a sha256 followed by ripemd160 (aka a hash160)" |
| 0x88 | OP_EQUALVERIFY | = OP_EQUAL, then OP_VERIFY: pops the top two; if they differ the script fails at once, if equal it leaves nothing on the stack | DEV: "OP_EQUALVERIFY runs OP_EQUAL and then OP_VERIFY in sequence"; PB: "consumes the top two elements and checks if they're equal. If ... not equal, the script stops immediately and fails" (code: `op_equal(stack) and op_verify(stack)`) |
| 0xac | OP_CHECKSIG | pops the pubkey (top) and the signature (below it); pushes 1 if the signature is valid for the pubkey, otherwise 0 | PB: "consumes two elements from the stack, the first being the pubkey and the second being a signature ... pushes a 1 ... otherwise ... a 0"; DEV: the same via SIGHASH; LMAB: "pushes a OP_1 on to the stack if the signature is valid", "If the signature is not valid, a OP_0 is pushed" |

The hex values of all four are confirmed by the LMAB `script/` table (76 OP_DUP, 88 OP_EQUALVERIFY, a9 OP_HASH160, ac OP_CHECKSIG). The LMAB table gives only hex and name and refers to a separate "Opcode Explained" page for behaviour (not read). I do not summarize the signature math.

What counts as valid after execution (differing wordings):

| Source | Wording |
|---|---|
| LMAB `script/` | valid if "the only element left on the stack is a OP_1 (or any non-zero value)"; invalid if the stack is empty, or the only element is OP_0, or "more than one element left on the stack", or the script exited early (e.g. OP_RETURN) |
| PB | "the top element of the stack must be nonzero"; an empty stack or top = 0 means invalid. In the code of `evaluate`: empty stack -> False, top = b'' -> False, otherwise True (extra elements below the top are NOT checked) |
| DEV | "If false is not at the top of the stack after the pubkey script has been evaluated, the transaction is valid" |

In sum: LMAB requires exactly one element, PB and DEV look only at the top of the stack. For pure P2PK and P2PKH there is no difference (a single element 1 remains).
PB caveat: the code concatenates scriptSig+scriptPubKey into one list ("a little bit of a cheat"); in reality the scriptSig is executed separately, and its resulting stack is passed into the execution of the scriptPubKey, so that scriptSig operations cannot affect the scriptPubKey commands. LMAB and DEV describe sequential execution without this detail.

## 2. Templates byte by byte

Public key (LMAB `keys/public-key/`; PB ch04): uncompressed = 65 bytes, prefix `04` + x(32) + y(32) ("Uncompressed public keys were used in the earliest versions"); compressed = 33 bytes, `02` (y even) or `03` (y odd) + x(32). PB ch04: `0x04` + x + y big-endian; for compressed "If y is even, it's 0x02; otherwise, it's 0x03". LMAB: a compressed key is mandatory only for P2WPKH/P2WSH; in P2PK/P2PKH both formats are allowed.

**P2PK** (LMAB `script/p2pk/`, `transaction/output/scriptpubkey/`; PB; DEV "Pubkey: `<pubkey> OP_CHECKSIG`", DEV: "generally aren't used in new transactions anymore")

| Part | hex | bytes | comment |
|---|---|---|---|
| push opcode | `41` (OP_PUSHBYTES_65) or `21` (OP_PUSHBYTES_33) | 1 | pubkey length (0x41 = 65, 0x21 = 33) |
| pubkey | `04`+64 bytes (65) or `02`/`03`+32 (33) | 65 / 33 | data |
| OP_CHECKSIG | `ac` | 1 | |
| total scriptPubKey | | 67 (uncompressed) / 35 (compressed) (mine: 1+65+1, 1+33+1) | LMAB example: `41 0411db93...a3 ac` |
| scriptSig | `<push len> <DER signature + sighash byte>` | e.g. `48`+72 | LMAB: "OP_PUSHBYTES_72 3045...01"; PB: "signature followed by a single sighash byte"; DEV: `<sig>` |

**P2PKH** (LMAB `script/p2pkh/`; DEV "Pubkey script: OP_DUP OP_HASH160 <PubKeyHash> OP_EQUALVERIFY OP_CHECKSIG / Signature script: <sig> <pubkey>"; PB)

| Part | hex | bytes | comment |
|---|---|---|---|
| OP_DUP | `76` | 1 | |
| OP_HASH160 | `a9` | 1 | |
| push 20 | `14` (OP_PUSHBYTES_20) | 1 | 0x14 = 20 |
| hash160 of pubkey | 20 bytes | 20 | |
| OP_EQUALVERIFY | `88` | 1 | |
| OP_CHECKSIG | `ac` | 1 | |
| total scriptPubKey | `76a914<20 bytes>88ac` | 25 (0x19) | PB: "just 25 bytes"; DEV raw example: "Bytes in pubkey script: 25", `76 a9 14 <20 bytes> 88 ac`; LMAB: `76a91455ae...4105 88ac` |

P2PKH scriptSig: `<push sig> <sig+sighash> <push pubkey> <pubkey>` (LMAB: `48 3045...01 21 03f0...4f31`, i.e. a 72-byte signature and a 33-byte key; DEV: "<sig> <pubkey>"; PB: "the SEC pubkey has moved from the ScriptPubKey to the ScriptSig"). LMAB: the pubkey in the scriptSig must be in the same format (compressed/uncompressed) that the hash160 was taken from; otherwise the hash will not match.

## 3. hash160

| Fact | Source |
|---|---|
| hash160(x) = RIPEMD160(SHA256(x)); the result is 160 bits = 20 bytes | PB ch06 ("sha256 and ripemd160 ... call that hash160 ... 160 bits or 20 bytes"); code `code-ch04/helper.py`: `hashlib.new('ripemd160', hashlib.sha256(s).digest()).digest()`; LMAB: "RIPEMD-160(SHA-256(data))"; DEV: "RIPEMD-160(SHA256())" |
| Computed over the whole serialized public key (SEC: 65 bytes `04...` or 33 bytes `02/03...`), prefix included. A different format = a different hash160 | PB ch04: "Take the SEC format (compressed or uncompressed) and do a sha256 ... followed by the ripemd160"; DEV: "a ECDSA public key derived from your 256-bit ECDSA private key"; LMAB p2pkh: you cannot lock to the hash of a compressed key and unlock with the uncompressed one |
| For P2SH it is the same hash160, but over the redeem script (in the serialization of raw transactions) | DEV Address Conversion; LMAB scriptpubkey |
| LMAB has no separate `keys/hash160/` page in the web.archive.org snapshots (404 "has not archived"); the definition is taken from the HASH160 tool on LMAB pages: "SHA-256 + RIPEMD-160. Used for shortening a public key or script before converting to an address." | LMAB (see the "could not be opened" section) |

## 4. P2PKH address

Algorithm (DEV Address Conversion; PB ch04; LMAB base58/address):

| Step | What | Source |
|---|---|---|
| 1 | `h = hash160(pubkey)` (20 bytes) | DEV, PB, LMAB |
| 2 | version byte before the hash: `00` mainnet P2PKH, `6f` testnet P2PKH, `05` mainnet P2SH, `c4` testnet P2SH | DEV (all four); PB (00/6f for addresses); LMAB base58 (00, 05, 6F, C4) |
| 3 | `payload = version + h` (21 bytes) | |
| 4 | `checksum = first 4 bytes of SHA256(SHA256(payload))` | DEV ("hash that twice with SHA256 ... first four bytes"); PB ("hash256 ... first 4 bytes"); LMAB: "First 4 bytes of hash256(data)" |
| 5 | `Base58(payload + checksum)` (25 bytes) | DEV: "BASE58(version . hash . checksum)"; PB: `encode_base58(b + hash256(b)[:4])` |

Base58: the alphabet is `123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz` (58 characters; `0`, `O`, `I`, `l` removed) (LMAB base58: "all the characters in the alphanumeric alphabet (62 in total), but remove ... 0, O, l, and I"; PB `BASE58_ALPHABET`; DEV `code_string`). Encoding: the number made from the bytes (big-endian) is divided by 58, the remainders give the digits (LMAB, PB, DEV). Leading zero bytes: each leading `0x00` becomes the character `1` (LMAB: "we convert every zero byte (0x00) at the start of a hexadecimal value to a 1 in base58"; PB `encode_base58` counts leading zeros and prepends `'1' * count`; DEV: "repeat(number_of_leading_zero_bytes) append code_string[0]"). So the version `00` itself produces the first `1` in the address (LMAB address: "version byte prefix of 00 to force the first character of the address to be a 1"). A P2PKH address starts with `1` (mainnet) or `m`/`n` (testnet) (LMAB p2pkh).

**The address is not stored on the blockchain.** LMAB address: "addresses themselves do not appear inside the raw data in the blockchain - they are simply a user-friendly alternative to sending each other raw locking scripts"; the wallet decodes the address and puts `76a914<hash>88ac` into the scriptPubKey (LMAB p2pkh: "it will decode it from base58 to extract the public key hash, then use that to construct a P2PKH locking script"). DEV: "Pubkey hashes are almost always sent encoded as Bitcoin addresses, which are base58-encoded strings containing an address version number, the hash, and an error-detection checksum". The checksum is for detecting typos (LMAB address: "Error Detection").
P2PK has no official address (LMAB p2pk: "A P2PK does not have an official address"); some explorers show an address by computing the hash160 of the key and encoding it as P2PKH (LMAB, genesis example `1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa`). See the cross-check below: mempool.space gives no address for P2PK.

## 5. P2PKH verification (stack)

What is executed is `<sig> <pubkey> OP_DUP OP_HASH160 <pubkeyhash> OP_EQUALVERIFY OP_CHECKSIG` (DEV: the scriptSig is executed first, then the scriptPubKey). Steps per DEV "P2PKH Stack Evaluation" and PB (stack, top on the right):

| # | Command | Stack after | Source / note |
|---|---|---|---|
| 1 | push `<sig>` | `sig` | DEV: "just data ... added to the stack" |
| 2 | push `<pubkey>` | `sig pubkey` | |
| 3 | OP_DUP | `sig pubkey pubkey` | |
| 4 | OP_HASH160 | `sig pubkey hash160(pubkey)` | DEV: "creates a hash of Bob's public key" |
| 5 | push `<pubkeyhash>` from the scriptPubKey | `sig pubkey hash160(pubkey) pubkeyhash` | DEV: "two copies of Bob's pubkey hash at the top" |
| 6 | OP_EQUALVERIFY | `sig pubkey` | compares the two hashes; if not equal -> the script fails at once |
| 7 | OP_CHECKSIG | `1` (or `0`) | checks the signature against the already confirmed pubkey |

Two ways to fail (PB): the pubkey does not give the needed hash160 (failure at OP_EQUALVERIFY), or the hash matched but the signature is wrong (result 0). LMAB `p2pkh` describes the same three steps in prose ("OP_DUPlicated and then OP_HASH160'ed ... OP_EQUALVERIFY ... OP_CHECKSIG ... puts an OP_1"); LMAB's stack pictures are absent from the text version of the page.

## 6. Other standard types (frame only)

| Type | scriptPubKey (hex frame) | Address | Source |
|---|---|---|---|
| P2SH | `a9 14 <20 bytes hash160(redeem script)> 87` (OP_HASH160 ... OP_EQUAL); LMAB: introduced in 2012 (BIP 16) | Base58Check, version `05`, starts with `3` | LMAB scriptpubkey, address; DEV (`OP_HASH160 <Hash160(redeemScript)> OP_EQUAL`) |
| P2WPKH | `00 14 <20 bytes hash160(pubkey)>` (OP_0 + push 20) | Bech32, `bc1q...`, 42 characters | LMAB scriptpubkey, address |
| P2WSH | `00 20 <32 bytes SHA-256(witness script)>` (OP_0 + push 32) | Bech32, `bc1q...`, 62 characters | LMAB |
| P2TR | `51 20 <32 bytes tweaked pubkey>` (OP_1 + push 32) | Bech32m, `bc1p...`, 62 characters | LMAB |

LMAB: P2WPKH/P2WSH/P2TR "do not actually use the fully-fledged Script language ... they're just fixed patterns of bytes", unlocked via the Witness. PB lists p2wpkh, p2wsh as standard, with details in the segwit chapter (not read). The DEV pages `devguide/transactions` and `reference/transactions` say almost nothing about SegWit and P2TR (the devguide has one paragraph about BIP 141 in the malleability section): the list of standard types there is "As of Bitcoin Core 0.9": P2PKH, P2SH, Multisig, Pubkey, Null Data. This is a discrepancy due to age: DEV describes the pre-SegWit state.

## 7. Check on block 100025 (`tests/data/tx_100025.json`)

The check used a mini-parser of raw_hex, classification, hash160 and Base58Check; for each tx it was verified that `sha256d(raw)[::-1] == txid_display`. The mempool.space responses were used for cross-checking.

Control vectors from the sources, all reproduced by my code: genesis pubkey -> `1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa` (LMAB p2pk); hash160 `bc73550c...a6d1` -> `1JBSCVF6VM6QjFZyTnbpLjoCJTQEqVbepG` (LMAB p2pkh); `fe6bb67a...6066` -> `1QCFfk2KvRmjeueeXBV5pvWmSwdekj9Xhv` (LMAB address); PB pubkey `0250863a...2352` -> hash160 `f54a5851...6e31` -> `1PMycacnJaSqwwJqjawXBErnLsZ7RkXUAs` (PB ch06); P2SH hash `308fd676...9f49` with `05` -> `367nfmoGGp7iXTR9YnWXntwuSuX2PTTzNv` (LMAB address).

**tx[3] output 0** (txid_display `ae1933ba2b7dc9702c96b99fb00f1df1392d9dea998a24b88d61974e8da8d2ab`, 1 000 000 sat):

| Step | Value |
|---|---|
| scriptPubKey | `76a9141a63b9abce33453ff15dc58070021d5ff978111a88ac` (25 bytes, frame `76a914`...`88ac`) |
| hash160 (from the script) | `1a63b9abce33453ff15dc58070021d5ff978111a` |
| version + hash160 | `001a63b9abce33453ff15dc58070021d5ff978111a` |
| checksum = sha256d(...)[:4] | `72bf87cc` |
| 25 bytes for Base58 | `001a63b9abce33453ff15dc58070021d5ff978111a72bf87cc` |
| address | **`13QY32EsncCDBksCFdiiCc3BUq4XskgcHy`** (matched the expected one) |

The first `1` of the address comes from the version byte `00`; the hash160 here does not start with `00`, so there are no other leading `1`s. Input of tx[3]: scriptSig of 139 bytes = `48` (push 72) + DER signature + `01` (sighash ALL) + `41` (push 65) + pubkey `049ffef1...9693` (uncompressed); the hash160 of this key is `b0dcbf97eabf4404e31d952477ce822dadbe7e10` (address `1H8ANdafjpqYntniT3Ddxh4xPBMCSz33pj`). This pair belongs to the PREVIOUS output (the one the input refers to); I do not check that output itself in this block.

**coinbase tx[0]** (txid_display `48f87a0cd2f4d2e127b331bf13eb690c77e1e3814e4df4920a10ae8209e3d737`, 5 000 000 000 sat): scriptPubKey = `41` + pubkey (65 bytes, `041da53329d6ec8b8a345ce65bbb7e55a84a8539f9f0abbf931ee277b19e78f26337f0fc36fd6782ebf3886b870db8392f3427ee48efdc62f94ff3766bd3ef3dbf`) + `ac`, 67 bytes in total, this is P2PK. hash160(pubkey) = `e27ef542b9c9ddc3efc727a6569d1be21a36c1ef`, the "as if P2PKH" address is `1MeboZ7Hj22K8LFaa9pdTu6TbrVVHgXaBd`. There is no address on the blockchain for this output (P2PK); this is exactly the "explorer" address from LMAB p2pk.

All outputs of the block (computed by my code):

| tx | vout | type | hash160 | address (mine) | mempool.space `scriptpubkey_address` | matched |
|---|---|---|---|---|---|---|
| 0 | 0 | P2PK | `e27ef542...c1ef` (from pubkey) | `1MeboZ7Hj22K8LFaa9pdTu6TbrVVHgXaBd` | none (`scriptpubkey_type: p2pk`, no address field) | scriptPubKey matched; the API has no address |
| 1 | 0 | P2PKH | `f419b8db...23d4` | `1PFgh1XwSy6ug12kq3SMuTGEYn31SLsW6M` | same | yes |
| 1 | 1 | P2PKH | `cadf4fc3...63d2` | `1KVh1iAp5ErUAmiQ4pL6LdxpKohRRLQNPN` | same | yes |
| 2 | 0 | P2PKH | `a983ad7c...6870` | `1GTJwYcg5SuAECxEti6afZUwYRx27cuRf7` | same | yes |
| 2 | 1 | P2PKH | `a6ebd699...7c23` | `1GDbhB8PHCZZCSMCTaEjUAaMLrVfaQt47H` | same | yes |
| 3 | 0 | P2PKH | `1a63b9ab...111a` | `13QY32EsncCDBksCFdiiCc3BUq4XskgcHy` | same | yes |
| 4 | 0 | P2PKH | `dfb8ae4f...e6f0` | `1MPvvdgP3E9iYEDX3izfjMLUanxeKSsXHs` | same | yes |
| 4 | 1 | P2PKH | `98e42c1a...41dc` | `1EwR3r5PRN7AnYJheqysc8HWpwr7RLeJPN` | same | yes |

Cross-check against mempool.space (`GET https://mempool.space/api/tx/<txid_display>`, all 5 requests HTTP 200, `status.block_height = 100025`): **7 of 7 P2PKH addresses matched, including tx[3] output 0 = 13QY32EsncCDBksCFdiiCc3BUq4XskgcHy; the scriptPubKey hex matched for all 8 outputs.** For the coinbase P2PK output the API returns no address, which agrees with LMAB p2pk ("A P2PK does not have an official address"); the address `1MeboZ7H...` is mine and there is nothing to check it against (this differs from the practice of some explorers that, per LMAB, show an address for P2PK; mempool.space did not show one in this response).

## 8. Discrepancies between sources (summary)

| Question | Option 1 | Option 2 |
|---|---|---|
| What is valid at the end | LMAB: exactly one non-empty non-zero element | PB, DEV: look only at the top of the stack |
| Name of scriptSig/scriptPubKey | LMAB, PB: ScriptSig / ScriptPubKey | DEV: "signature script / pubkey script" (also scriptSig / scriptPubKey) |
| Push data | LMAB: OP_PUSHBYTES_N (0x01-0x4b) | PB: "element"; DEV: "data pushing opcodes 0x00 to 0x4e" (including PUSHDATA1/2/4) |
| How the two scripts are executed | PB: concatenated into one list in the teaching code (and it is honestly noted that Core does it differently) | LMAB, DEV: sequentially, scriptSig first |
| Address for P2PK | LMAB: no official one, explorers show the P2PKH equivalent | mempool.space (my request): no address field |
| PB `raw_serialize` size (code) | in `script.py` there is `if length < 75 ... elif length > 75 and length < 0x100`; an element of exactly 75 bytes falls into neither branch (while `parse` reads the range 1..75 inclusive). This is my observation on the master code; the chapter text says "between 1 and 75 inclusive" | the chapter text is correct, a code/text discrepancy |
| PB teaching `op.py` | `op_hash160`, `op_checksig` in `code-ch06/op.py` are empty stubs (`raise NotImplementedError`, exercises) | implementations are in `code-ch06/answers.py` (`op_hash160`: pop, `hash160`, push; `op_checksig`: needs z, signature, SEC pubkey) |
| Which types are standard | DEV: P2PKH, P2SH, Multisig, Pubkey, Null Data (Core 0.9, pre-SegWit) | LMAB: P2WPKH, P2WSH, P2TR added |

## 9. What was read in full, skimmed, could not be opened

In full (text):
- LMAB `transaction/output/scriptpubkey/`, `script/p2pk/`, `script/p2pkh/`, `keys/address/` (except the tail about Bech32m history), `keys/base58/` (up to the Ruby code and the description of the Base58Check widgets).
- PB `ch06.asciidoc` (text, without pictures/stack diagrams, which are absent from the plain asciidoc), `code-ch06/script.py` (parse/serialize/evaluate), the needed functions of `code-ch06/op.py` (op_dup, op_equal, op_equalverify, op_verify, the op_hash160/op_checksig stubs), `code-ch06/answers.py` (op_hash160), `code-ch04/helper.py` (hash160, hash256, encode_base58, encode_base58_checksum), the Base58/Address Format section of `ch04.asciidoc`.
- DEV devguide: P2PKH Script Validation, Standard Transactions (P2PKH, P2SH, Pubkey); DEV reference: OpCodes, Address Conversion, the raw transaction example.

Skimmed:
- LMAB `script/` (read: the introduction, the opcodes table, the Data/push section, Execution/Validity/Location/Standard Scripts; the puzzle examples and the Limits section skipped).
- LMAB `keys/public-key/` (only the 04/02/03 formats and where the key sits in P2PK/P2PKH/P2WPKH; skipped the curve math and code, as scoped).
- LMAB `keys/base58/` tail (WIF, extended keys, code) and `keys/address/` tail (Bech32, Bech32m, history).
- PB ch04: the SEC section was read selectively (prefixes 04, 02/03, the address algorithm); the rest (ECDSA/DER/WIF) not read. PB `code-ch06/op.py` not read in full (only the functions listed).
- DEV: the other sections of the devguide (P2SH details, multisig, malleability, fees) and the reference (tx format, coinbase) were only skimmed by headings.

Could not be opened / absent:
- The live site learnmeabitcoin.com: HTTP 403 (WebFetch), web.archive.org snapshots were used (dates above).
- LMAB `keys/hash160/`: web.archive.org "has not archived that URL" (404); the separate page may not exist. The hash160 definition was taken from the built-in tools of other LMAB pages.
- Pictures/diagrams of the stack steps on LMAB pages (absent from the text); the stack steps for P2PKH were taken from DEV and PB (text).
- LMAB "Opcode Explained" (description of opcode behaviour), BIP-16/141/173 were not opened.
- The mempool.space API for tx[0] returned no address (the field is absent); this is not a request error.
