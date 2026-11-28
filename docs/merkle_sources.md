# Merkle Tree in Bitcoin: notes on primary sources

Sources (abbreviations): **LMAB** = learnmeabitcoin.com/technical/block/merkle-root/ (version of 06 Jan 2026); **PB** = Programming Bitcoin, ch. 11 (Song), `ch11.asciidoc` + `code-ch11/` from github.com/jimmysong/programmingbitcoin; **DEV** = developer.bitcoin.org/reference/block_chain.html (section "Merkle Trees"); **WIKI** = en.bitcoin.it/wiki/Protocol_documentation#Merkle_Trees; **CORE** = bitcoin/bitcoin `src/consensus/merkle.cpp`.
LMAB returns 403 to bots, so the text was taken from a web.archive.org snapshot. Quotes are verbatim, explanations are mine. Not read: the DEV pages on `merkleblock`/SPV (p2p-reference), BIP-141 in full, the CVE-2012-2459 sources beyond the CORE comment.

Notation convention: **[raw]** = raw bytes (as in the block / natural / internal byte order); **[explorer]** = the explorer's view (reverse / RPC byte order). In code everything is raw, `display(raw) = raw[::-1].hex()`. Reversal = order of WHOLE bytes (not bits, not hex digits). Hash function: `sha256d(b: bytes) -> bytes`.

## 0. Terminology table

| Concept | LMAB | PB | DEV | WIKI / CORE |
|---|---|---|---|---|
| transaction hash, tree leaf | TXID (hash without witness) | transaction hash / `tx_hash` | TXID | WIKI: "double-SHA-256 hashes of the byte streams of the transactions"; CORE: `GetHash()` (txid), for the witness tree `GetWitnessHash()` |
| hash including witness | wTXID (separate page) | not introduced (the book predates the SegWit details) | not here | CORE: wtxid |
| tree root | merkle root | Merkle root | merkle root hash | merkle root |
| result of merging a pair | (hash of pair; no separate term) | **Merkle parent** (`merkle_parent`) | "row" | WIKI: "row"; CORE: "level" |
| all parents of a level | "Take the resulting hashes" | **Merkle parent level** (`merkle_parent_level`) | row / "intermediate merkle tree rows" | WIKI "row", CORE `hashes` at each iteration |
| path needed for verification | **merkle proof**; elements = "branches", marked left/right | **proof of inclusion**; in a network message = **Merkle block** (`hashes` + `flags`) | not described in this section | CORE: `MerkleComputation` -> `path` ("merkle path") |
| byte order "as out of SHA" | **natural byte order** | "little-endian" (for both leaves and root) | **internal byte order** | WIKI does not introduce a term |
| byte order "as in the explorer" | **reverse byte order** | no term; `[::-1]` in code | not mentioned | WIKI: "little-endian notation" (this is what it calls the explorer display) |
| degenerate block | "single transaction ... merkle root is the same as the TXID" | (in code: `merkle_parent_level` raises an error for 1 element) | "coinbase TXID is used as the merkle root hash" | CORE: the `while (hashes.size() > 1)` loop does not run |

Confusion: PB calls the byte order of hashes in the tree "little-endian", although this is not a number but simply the raw SHA-256 bytes (LMAB calls this natural). WIKI calls "little-endian" what LMAB calls reverse (explorer). The same word with the opposite meaning: go by context, not by the word.

## 1. Why

The 80-byte header contains the merkle root field: 32 bytes, offset 36..68 (in raw bytes). This field is `Block.merkle_root: bytes`.

LMAB: "A merkle root is created by hashing together pairs of TXID s to get a short and unique fingerprint for all the transactions in a block."
LMAB: "In other words, the merkle root is what connects the block header to the transactions in the block."
DEV: "...ensuring that none of those transactions can be modified without modifying the header."
Consequence: PoW protects only the 80 header bytes, but through the root it protects the whole list of transactions as well. Second consequence (section 4): the inclusion of one tx can be proven without the others.

## 2. Construction algorithm

PB (verbatim):
> 1. Hash all the items of the ordered list with the provided hash function.
> 2. If there is exactly 1 hash, we are done.
> 3. Otherwise, if there is an odd number of hashes, we duplicate the last hash in the list and add it to the end so that we have an even number of hashes.
> 4. We pair the hashes in order and hash the concatenation to get the parent level, which should have half the number of hashes.
> 5. Go to #2.

For a block, step 1 is already done: the "items" are transactions, their hash = txid. DEV: "The coinbase transaction's TXID is always placed first."; leaf order = transaction order in the block.

DEV on concatenation: "Each pair is concatenated together as 64 raw bytes and SHA256(SHA256()) hashed to form a second row of hashes."
DEV on odd counts: "If there are an odd (non-even) number of TXIDs, the last TXID is concatenated with a copy of itself and hashed."
PB: P = H(L || R), "|| denotes concatenation".

The resulting steps (mine, forms indicated):
1. Leaf_i = txid_i **[raw]**, 32 bytes. Order = tx order in the block.
2. Odd level length: append a copy of the last element (**at every level, not only at the leaves**).
3. Parent = `sha256d(left + right)`, input 64 bytes **[raw]**, output 32 bytes **[raw]**.
4. Repeat until a single hash remains. Levels = ceil(log2 N).
5. The result **[raw]** is compared with `header[36:68]` **[raw]**.

Special case, 1 transaction: DEV: "If a block only has a coinbase transaction, the coinbase TXID is used as the merkle root hash." LMAB: "If there is only one transaction in a block, the merkle root will be the same as the TXID for that transaction." No hashing at all. (LMAB admits in its Thanks section that an early version of the Ruby code got this wrong.)
Block with 2 txs: DEV: the pair is concatenated and hashed once.

PB code (code-ch11/answers.py, answer1-3), as is:
```python
def merkle_parent(hash1, hash2):
    return hash256(hash1 + hash2)

def merkle_parent_level(hashes):
    if len(hashes) == 1:
        raise RuntimeError('Cannot take a parent level with only 1 item')
    if len(hashes) % 2 == 1:
        hashes.append(hashes[-1])
    parent_level = []
    for i in range(0, len(hashes), 2):
        parent = merkle_parent(hashes[i], hashes[i + 1])
        parent_level.append(parent)
    return parent_level

def merkle_root(hashes):
    current_level = hashes
    while len(current_level) > 1:
        current_level = merkle_parent_level(current_level)
    return current_level[0]
```
Remarks: (a) these functions take and return bytes and know nothing about byte order (order is the caller's responsibility, section 3). (b) `hashes.append` mutates the caller's input list: if the list is reused, an extra element shows up at level 0. A trap for your own code.
(c) The PB variant handles a 1-tx block: `merkle_root([x])` returns `x` (the loop does not run), which matches LMAB/DEV.

CORE (`ComputeMerkleRoot`) does the same iteratively: `if (hashes.size() & 1) hashes.push_back(hashes.back());` then hashes pairs of 64 bytes.

WIKI: a 3-tx example: `d4 = dhash(c) # a, b, c are 3. that's an odd number, so we take the c twice`, `d7 = dhash(d5 concat d6)`. Note: WIKI hashes `c` in d4 as a "transaction byte stream" (leaf = dhash(tx)), and duplicates the already computed leaf; in code you duplicate the leaf (txid), you do not recompute it.

## 3. The main confusion: byte order

- The explorer/API/RPC show txid and merkle root **[explorer]**, i.e. reversed.
- SHA-256d produces 32 bytes; these (**[raw]**) are what sits in the block and in the header, and these are what pairs are concatenated from.
- If you concatenate the hex strings **[explorer]** straight from the explorer, you get a different, wrong hash (with no error).

LMAB: "TXIDs must be in natural byte order when creating the merkle root. The resulting merkle root will also be in natural byte order, but it gets displayed in reverse byte order on blockchain explorers."
LMAB (tool): "The TXIDs should be input in reverse byte order (as they appear on blockchain explorers), but they are converted to natural byte order before the merkle root is calculated."
DEV: "TXIDs and intermediate hashes are always in internal byte order when they're concatenated, and the resulting merkle root is also in internal byte order when it's placed in the block header."
PB: "Specifically, we use little-endian ordering for the leaves of the Merkle tree. After we calculate the Merkle root, we use little-endian ordering again. In practice, this means reversing the leaves before we start and reversing the root at the end".
WIKI: "Hashes in Merkle Tree displayed in the Block Explorer are of little-endian notation. For some implementations and calculations, the bytes need to be reversed before they are hashed, and again after the hashing operation."

How this looks in PB code (answers.py, answer4):
```python
def validate_merkle_root(self):
    hashes = [h[::-1] for h in self.tx_hashes]
    root = merkle_root(hashes)
    return root[::-1] == self.merkle_root
```
Here `tx_hashes` arrive **[explorer]** (in PB `Tx.hash()` returns `hash256(self.serialize())[::-1]`, i.e. the explorer view); on input they are reversed to **[raw]**, `merkle_root` works with **[raw]**, on output `root[::-1]` gives **[explorer]**, and it is compared with `self.merkle_root`, which PB also reverses when parsing the header (`merkle_root = s.read(32)[::-1]`) **[explorer]**. So PB stores everything "for display" and reverses at the boundaries.

Table of which form applies at which step:

| Step | Value | Form |
|---|---|---|
| input from API/explorer | txid_i | [explorer] |
| `bytes.fromhex(t)[::-1]` | leaf | [raw] |
| concatenation `left + right` | 64 bytes | [raw] |
| `sha256d(...)` | intermediate hashes | [raw] |
| root | root | [raw] |
| `header[36:68]` | merkle_root in `Block` | [raw] |
| comparison | root == header[36:68] | both [raw] |
| output for a human | `root[::-1].hex()` | [explorer] |

If your own `Block` class stores `merkle_root` as [raw] (our convention), the PB-style `root[::-1] == self.merkle_root` cannot be carried over: in PB the field is reversed. Compare without reversing.

## 4. Merkle proof (SPV)

LMAB: "a merkle tree provides an efficient way to prove that something is in a set, without having to know the full set."
LMAB: "we only need to know some of the branches along the path of the tree to check that a TXID was used to create the root hash". The proof: txid + a list of neighbouring branches marked left/right ("so that you can concatenate each pair in the correct order").
LMAB on verification: "we just start with the TXID, then recursively concatenate and hash through this merkle proof to confirm that we get the same result as the merkle root as found in the block header."

Size, LMAB (block 00000000000000000027ad67588ebcf18eabe2250c411e6b79ad1c009b4cb54f): "Without a merkle root. We would need to download 75,232 bytes (2,351 x 32 byte TXIDs)... With a merkle root. We only need to download 384 bytes (12 x 32 byte branches...)". In total ~ceil(log2 N) hashes (2351 txs -> 12 branches). My estimate for a block with N txs: ceil(log2 N) * 32 bytes.

Verification algorithm (my steps): `h = txid` [raw]; for each branch `(sib, side)`: `h = sha256d(sib + h)` if sib is on the left, otherwise `sha256d(h + sib)`; at the end `h == header_merkle_root` [raw]. The side at each level must be known (the tx position gives it via the bits of the index). The LMAB example gives branches in **[explorer]**: in code they must be converted to [raw] before concatenation. Duplication of the last element (section 2) works here too: if the sibling is the node itself, it sits on the right.

PB: the structure of the `merkleblock` message: header fields + `total` (number of txs, number of leaves) + `hashes` + `flags`. The tree is built from `total`: "Because Merkle trees are built from the leaves upward, the only thing a light client needs is the number of leaves that exist to know the structure." Flags go in depth-first order: bit 0 = the node's value is given in `hashes`; bit 1 = an internal node computed by the client; for a leaf, bit 1 = the tx of interest (its hash is also in `hashes`). In PB's `parse`: `hashes.append(s.read(32)[::-1])`, i.e. the hashes in `merkleblock` arrive [raw] over the network and PB reverses them; `is_valid` checks `root[::-1] == self.merkle_root`.
SPV security, PB: it proves inclusion in a block with valid PoW, but "This does not guarantee that the transaction is in the longest blockchain"; the cost: the node serving the proof knows which txs you are interested in ("you lose some privacy by using SPV"). This is the motivation for BIP-157/158 (not mentioned in ch. 11, my conclusion).

## 5. Known issues

CVE-2012-2459. PB: "There was a denial-of-service vector due to the duplication of the last item in Merkle trees, which caused some nodes to invalidate blocks even if they were valid." (Bitcoin 0.4-0.6.)
CORE (comment in `merkle.cpp`): "if the number of hashes in the list at a given level is odd, the last one is duplicated before computing the next level (which is unusual in Merkle trees). This results in certain sequences of transactions leading to the same merkle root." CORE example: the lists `[1,2,3,4,5,6]` and `[1,2,3,4,5,6,5,6]` give the same root, "because the hash of both of (F) and (F,F) is C".
CORE on the consequence: substituting the list gives "the same merkle root, and the same block hash as the original without duplication"; if a node permanently marks such a block invalid, it will not accept the genuine one.
CORE on the defence: "We defend against this by detecting the case where we would hash two identical hashes at the end of the list together, and treating that identically to the block having an invalid merkle root." In code: `if (hashes[pos] == hashes[pos + 1]) mutation = true;` at every level, because "equal pairs can appear above the leaves".
CORE also warns: "If you're reading this because you're learning about crypto and/or designing a new system that will use merkle trees... the following merkle tree algorithm has a serious flaw".
For exercises: a root check without this defence (as in PB) accepts a mutated list. Dedicated tests for this are useful.

64-byte transactions: neither LMAB, PB, DEV, WIKI nor the CORE comment mention them. From me, without a quote: an internal tree node is also 64 bytes (`left + right`), so a tx of exactly 64 bytes can in principle be confused with an internal node in a merkle proof; this is a topic for separate reading and is not needed now.

## 6. Later, not now: witness commitment

With SegWit (BIP-141), the coinbase carries a commitment to a second tree built from **wtxid**; the coinbase leaf in this tree is zero. CORE: `leaves.emplace_back(); // The witness hash of the coinbase is 0.`, the other leaves are `GetWitnessHash()`; the same `ComputeMerkleRoot` function. The header still carries only the ordinary (txid) root.

## 7. Numeric example

PB, test_merkle_parent (code-ch11/helper.py); PB does not state the forms, the function takes and returns bytes, so these are **[raw]** (hex notation, bytes not reversed):
- hash0 = `c117ea8ec828342f4dfb0ad6bd140e03a50720ece40169ee38bdc15d9eb64cf5`
- hash1 = `c131474164b412e3406696da1ee20ab0fc9bf41c8f05fa8ceea7a08d672d7cc5`
- `merkle_parent(hash0, hash1)` = `8b30c5ba100f6f2e5ad1e2a742e5020491240f8eb514fe97c713c31718ad7ecd`
The same file has the tests `test_merkle_parent_level` (11 -> 6 hashes, odd) and `test_merkle_root` (12 hashes, result `acbcab8bcc1af95d8d563b77d24c3d19b18f1486383d75a5085c4e86c86beed6`, **[raw]**). This is a good first unit test: it checks argument order and duplication without any network.

LMAB, a 4-tx example (block 000000000003ba27aa200b1cecaad478d2b00432346c3f1f3986da1afd33e506 **[explorer]**), txid **[explorer]**:
- `8c14f0db3df150123e6f3dbbf30f8b955a8249b62ac1d1ff16284aefa3d06d87`
- `fff2525b8931402dd09222c50775608f75787bd2b87e56995a7bdd30f79702c4`
- `6359f0868171b1d194cbee1af2f16ea598ae8fad666d9b012c8ed2b79a236ec4`
- `e9a66845e05d5abc0ad04ec80f774a7e585c6e8db975962d069a522137b80c1d`
- root per LMAB: `f3e94742aca4b5ef85488dc37c06c3282295ffec960994b2c0d5ac2a25a95766` **[explorer]**. Each txid must be reversed before concatenation (`x.scan(/../).reverse`), as in their Ruby code.

## 8. Exercise data

Located in `tests/data/`: the txid list of the large block 974676 (`merkle_974676_txids.json`, explorer view) and a small real block with an odd number of txs at several levels (`merkle_small_block.json`: height, hash, txids, raw header). The task: compute the root in raw bytes and compare it with `header[36:68]`. Answers are not given here.
