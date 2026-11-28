# Proof of Work: notes on primary sources

Sources (abbreviations): **LMAB** = learnmeabitcoin.com; **PB** = Programming Bitcoin, ch. 9 (Song); **WIKI** = en.bitcoin.it/wiki/Difficulty; **DEV** = developer.bitcoin.org reference (block_chain); **CORE** = bitcoin/bitcoin src (arith_uint256.cpp, pow.cpp), for cross-checking edge cases.
LMAB returns 403 to bots, so the text was taken from web.archive.org snapshots (2025). Quotes are verbatim, explanations are mine.

## 0. Terminology table (the same thing under different names)

| Concept | LMAB | PB | WIKI | DEV |
|---|---|---|---|---|
| 4-byte header field | Bits | bits | "Bits" (packed target) | nBits |
| high byte of compact | exponent | exponent | (`0x1b` in the formula) | exponent / "base-256 scientific notation" |
| 3 mantissa bytes | coefficient | coefficient | (`0x0404cb` in the formula) | **significand** |
| 256-bit threshold number | target | target | target / current_target | "target threshold" |
| hash byte order "as out of SHA" | **natural byte order** (= internal, native) | "little-endian" | not mentioned | **internal byte order** |
| hash order "as in the explorer" | **reverse byte order** (= RPC byte order) | no term | not mentioned | not mentioned |
| "reference" difficulty 1 | max target | `lowest` (in code) | difficulty_1_target (pdiff / bdiff) | "Difficulty 1" = `0x1d00ffff` |
| retarget window | target adjustment period | difficulty adjustment period | "every 2016 blocks" | (not in this section) |

Careful: the word "little-endian" in PB means both the hash byte order and the order of the mantissa in bits. In LMAB, natural order and little-endian are "sometimes referred to" as synonyms, but there is an immediate warning that they are not the same thing (see section 3).

## 1. Where bits sits in the 80-byte header

Offsets (mine, from field sizes): version 0-3, previous block 4-35, merkle root 36-67, time 68-71, **bits 72-75**, **nonce 76-79**.

LMAB, block structure table (https://learnmeabitcoin.com/technical/block/):
- Version: 4 bytes, little-endian; Previous Block: 32 bytes, natural byte order; Merkle Root: 32 bytes, natural byte order; Time: 4 bytes, little-endian.
- "Bits | 4 bytes | little-endian | A compact representation of the current target."
- Nonce: 4 bytes, little-endian.
- "Note: Natural byte order is effectively the same as little-endian."
- Their block 1 example: `... 61bc6649 ffff001d 01e36299 ...`, i.e. bits sits in the raw bytes as `ff ff 00 1d`: the exponent is the **last** byte in the raw header.

DEV: "The hashes are in internal byte order; the other values are all in little-endian order." Example `30c31b18 ... Target: 0x1bc330 * 256**(0x18-3)`: the raw bytes `30 c3 1b 18` read as the LE number `0x181bc330`; exponent=0x18 (last byte), significand=0x1bc330.

PB: "The first is the exponent, which is the last byte. The second is the coefficient, which is the other three bytes in little-endian." PB example: bits = `e93c0118` (raw bytes), exponent = 0x18, coefficient = `e93c01` read as LE.

Confusion: on the Bits page, LMAB's interactive description says "Exponent (First Byte)" and shows `Bits: 1705dd01` (exponent on the left). This is bits in "printed" notation (as the number `0x1705dd01`), while in the raw header bytes the same field looks like `01 dd 05 17`. The same Block page shows the header order as little-endian. Always check which form a string is in: raw bytes or a number.

Nonce (LMAB, /technical/block/nonce/): "The nonce is a 4-byte field that can hold numbers between 0 and 4294967295"; "Miners increment the nonce value when mining so that they can get completely different hash results". PB: "Nonce stands for 'number used only once,' or n-once."

## 2. Compact bits -> target

Formula, PB: `target = coefficient × 256^(exponent − 3)`.
LMAB (Bits page): `target = coefficient * 2 **( 8 * (exponent - 3 ))`; "To convert bits to a target, you shift the coefficient the specified number of bytes to the left as indicated by the exponent." Their example: `Bits: 1705dd01`, coefficient `05dd01`, exponent `0x17 = 23 bytes`.
WIKI: "if the packed target in the block is 0x1b0404cb (stored in little-endian order: cb 04 04 1b), the hexadecimal target is 0x0404cb * 2**(8*(0x1b - 3))".
DEV: compact "works like a base-256 version of scientific notation".

PB code (code-ch09/answers.py, answer9), as is:
```python
def bits_to_target(bits):
    exponent = bits[-1]
    coefficient = little_endian_to_int(bits[:-1])
    return coefficient * 256**(exponent - 3)
```
The inverse, PB (code-ch09/helper.py, source1), as is:
```python
def target_to_bits(target):
    '''Turns a target integer back into bits'''
    raw_bytes = target.to_bytes(32, 'big')
    raw_bytes = raw_bytes.lstrip(b'\x00')  # <1>
    if raw_bytes[0] > 0x7f:  # <2>
        exponent = len(raw_bytes) + 1
        coefficient = b'\x00' + raw_bytes[:2]
    else:
        exponent = len(raw_bytes)  # <3>
        coefficient = raw_bytes[:3]  # <4>
    new_bits = coefficient[::-1] + bytes([exponent])  # <5>
    return new_bits
```
The bits argument here is `bytes` in raw (LE) form, not an int.

Sign bit and edge cases:
- PB (annotation <2>): "If the first bit in the coefficient is a 1, the bits field is interpreted as a negative number. Since the target is always positive for us, we shift everything over by 1 byte if the first bit is 1."
- LMAB: "The first significant byte for the coefficient must be below 80. If it's not, you have to take the preceding 00 as the first byte." Their example: block 489,888, `1800eb30` instead of `17eb304f`; "That's why some bits fields have a coefficient that starts with 00."
- WIKI: "this packed format contains a sign bit in the 24th bit ... the largest legal value for the lower 24 bits is 0x7fffff. Additionally, 0x008000 is the smallest legal value for the lower 24 bits since targets are always stored with the lowest possible exponent."
- DEV: "allowing the target threshold to be negative if the high bit of the significand is set ... When parsing nBits, Bitcoin Core converts a negative target threshold into a target of zero"; on creation: "divides the significand by 256 and increases the exponent by 1".
- Small exponent (exponent <= 3): neither PB, LMAB nor WIKI cover it. The formula `256^(exponent-3)` gives a negative power, and PB's `bits_to_target` breaks on it (fractional result / wrong shift). It is covered only in CORE `SetCompact`: `if (nSize <= 3) { nWord >>= 8 * (3 - nSize); ...}`, and in the DEV test table (`0x01003456 -> 0x00`, `0x01123456 -> 0x12`, `0x02008000 -> 0x80`). It does not occur on mainnet, but keep it in mind for the general case.
- CORE: `nWord = nCompact & 0x007fffff`; negative = `nWord != 0 && (nCompact & 0x00800000) != 0`; there is also an overflow check.
- Precision loss (LMAB): after recalculation the target is truncated to 3 significant bytes; "it's actually the precision of the bits field that the block hash has to get below" (i.e. it is the truncated target that is valid).

## 3. Validity condition: hash as a number vs target

Verbatim:
- PB: "We already learned that proof-of-work can be calculated by computing the hash256 of the block header and interpreting this as a little-endian integer. If this number is lower than the target, we have a valid proof-of-work."
- PB, comment in the check_pow template: "interpret this hash as a little-endian number; return whether this integer is less than the target".
- DEV: "The target threshold is a 256-bit unsigned integer which a header hash must be equal to or below in order for that header to be a valid part of the block chain."
- LMAB (target): "a block hash for a candidate block must get equal to or below to add the block on to the blockchain."
- WIKI: "Valid blocks must have a hash below this target."

PB code (answer11), as is:
```python
def check_pow(self):
    sha = hash256(self.serialize())
    proof = little_endian_to_int(sha)
    return proof < self.target()
```
Byte order: the **raw hash256 output is taken without reversal** and interpreted as a little-endian int. LMAB (/technical/general/byte-order/) explains the same thing through two representations: "Natural Byte Order (Little Endian): Block Hash (Bytes): 6fe28c0a...00000000" (zeros on the right) and "Reverse Byte Order (Big-Endian): 000000000019d668..." (zeros on the left, as in the explorer); the integer is the same in both. Verbatim: "Whenever you're working with transaction/block hashes internally ... you use the natural byte order. Whenever you're displaying or searching for transaction/block hashes, you use the reverse byte order."
Equivalent: reverse the hash and read it as big-endian. The hook: the zeros in the "pretty" explorer hash are on the left; in the raw SHA-256d output they are on the right.

Discrepancies/traps:
1. Strictness: PB `<`, DEV and LMAB "equal to or below" (CORE rejects only `hash > target`, i.e. equality is allowed); WIKI "below". In practice equality is impossible, but the wordings differ.
2. "Little-endian" in PB vs "natural byte order" in LMAB: LMAB explicitly writes "These byte orders are not to be confused with little-endian and big-endian ... (which are the byte orders used for representing numbers)", but itself says natural "is sometimes referred to as little-endian". For a hash, natural == LE reading of the number.
3. The block hash from the explorer (reverse) cannot be passed to `little_endian_to_int` directly: the result will be a different number.
4. What is compared is the hash of the header (80 bytes) against the target from the bits of the same header; bits must also match the value expected by the retarget rules (PB: "If the block doesn't have the correct bits ... we can safely reject that block").

## 4. Difficulty

- WIKI: "Difficulty is a measure of how difficult it is to find a hash below a given target." Formula: `difficulty = difficulty_1_target / current_target`.
- PB: "difficulty is inversely proportional to the target"; `difficulty = 0xffff × 256^(0x1d − 3) / target`; "The difficulty of Bitcoin at the genesis block was 1."
- LMAB (beginners/guide/difficulty): `target = max target / difficulty`; "The higher the difficulty, the lower the target." LMAB (target page): max/initial target = `00000000ffff0000...00`, "hard-coded into the source code of every Bitcoin node ... It's also the maximum possible target value."
- DEV: "Difficulty 1, the minimum allowed difficulty, is represented on mainnet and the current testnet by the nBits value 0x1d00ffff." (regtest: `0x207fffff`.)

PB code (answer10), as is:
```python
def difficulty(self):
    lowest = 0xffff * 256**(0x1d - 3)
    return lowest / self.target()
```
pdiff vs bdiff (WIKI only): "Traditionally, [difficulty_1_target] represents a hash where the leading 32 bits are zero and the rest are one (this is known as 'pool difficulty' or 'pdiff'). The Bitcoin protocol represents targets as a custom floating point type with limited precision; as a result, Bitcoin clients often approximate difficulty based on this (this is known as 'bdiff')." Example for `0x1b0404cb`: bdiff 16307.420938523983, pdiff 16307.669773817162.
What PB actually uses: `0xffff * 256**(0x1d-3)` = `0x00000000ffff0000...` = **bdiff** (i.e. the same as "difficulty 1" in Core). PB and LMAB say nothing about pdiff.
Traps: WIKI calls the max target "maximum_target"/difficulty_1_target; PB uses `lowest`, where "lowest" = the lowest difficulty. LMAB notes: "Converting from difficulty to target is not always accurate ... difficulty is a floating point number", so the target cannot be restored exactly from difficulty; PB divides int by int, getting a float (also a loss of precision).

## 5. Retarget every 2016 blocks

- PB: "each group of 2,016 blocks is called a difficulty adjustment period"; `time_differential = (timestamp of last block in period) – (timestamp of first block in period)`; `new_target = previous_target * time_differential / (2 weeks)`.
- The limit: "if it's greater than 8 weeks, 8 weeks is used, and if it's less than 3.5 days, 3.5 days is used. This way, the new target cannot change more than four times in either direction." LMAB: "Target adjustments are limited by a factor of 4. So the maximum adjustment is either x0.25 or x4."
- Target time: 2016 * 10 min = 20160 min = 14 days = 1 209 600 s (LMAB: `2016 * 600 = 1209600`).
- Direction: blocks faster than 10 min -> target goes down (harder); slower -> target goes up (LMAB).

PB code (answer13), as is (`TWO_WEEKS = 60*60*24*14` in helper.py):
```python
def calculate_new_bits(previous_bits, time_differential):
    if time_differential > TWO_WEEKS * 4:
        time_differential = TWO_WEEKS * 4
    if time_differential < TWO_WEEKS // 4:
        time_differential = TWO_WEEKS // 4
    new_target = bits_to_target(previous_bits) * time_differential // TWO_WEEKS
    return target_to_bits(new_target)
```
Discrepancies: (a) in the helper.py template the comment says "if the new target is bigger than MAX_TARGET, set to MAX_TARGET", but the answer has **no** such check; Core clamps to `powLimit` (LMAB: at the start the target did not change for 15 periods, "already at the maximum value"). (b) CORE clamps `nActualTimespan` to [timespan/4, timespan*4] in the same way, but computes on `arith_uint256` and then `SetCompact(GetCompact())` truncates to bits; PB truncates via `target_to_bits`. (c) 3.5 days = `TWO_WEEKS // 4` = 302400 s; the template comment says "half a week" (the same value).

Off-by-one:
- PB: "Satoshi unfortunately had another off-by-one error here, as the timestamp differential calculation looks at the first and last blocks of the 2,016-block difficulty adjustment period ... The time differential is therefore the difference of blocks that are 2,015 blocks apart instead of 2,016 blocks apart."
- LMAB: "Target adjustments are actually calculated using the time across 2015 blocks (e.g. 403199 - 401184 = 2015), and not across 2016 blocks as you would expect. This was an implementation error in the code, and it still exists today."
- CORE: `nHeightFirst = pindexLast->nHeight - (DifficultyAdjustmentInterval()-1)`; i.e. the first block of the window = last minus 2015, while the expected time is still `2016*600`.
Trap: PB's comment (the code annotations) says "find the last 2,015 blocks", while the prose says "2,016-block period"; and in LMAB's difficulty page the example `expected = 2016 * 600` is divided by the actual. Do not substitute 2015 into the expected time.
Also: LMAB uses `difficulty x ratio` (expected/actual), PB uses `target * actual/expected`. These are the same thing (difficulty is inversely proportional to target).

## 6. Difficulty <-> hash rate (WIKI, section "What network hash rate results in a given difficulty?")

The PB and LMAB pages (target, difficulty) have no hash rate formula.
- "The hash is effectively a random number between 0 and 2**256-1. The offset for difficulty 1 is 0xffff * 2**208 and for difficulty D is (0xffff * 2**208)/D."
- "The expected number of hashes we need to calculate to find a block with difficulty D is therefore D * 2**256 / (0xffff * 2**208) or just D * 2**48 / 0xffff".
- "...so we were calculating (D * 2**48 / 0xffff) hashes in 600 seconds. That means the hash rate of the network was D * 2**48 / 0xffff / 600 ... Can be further simplified to D * 2**32 / 600 without much loss of accuracy."
- "At difficulty 1, that is around 7 Mhashes per second."; time to your own block: "time = difficulty * 2**32 / hashrate".
Trap: `2**48/0xffff` is exactly 2**32 * (2**16/0xffff) = 2**32 * 1.0000153; so the "simplification" with 2**32 gives an error of the order of 1.5e-5. The formulas assume a bdiff-style target (`0xffff·2^208`); with the pdiff definition (`2^224`) the factor would be exactly `2**32`.

## Summary of discrepancies
1. Strict `<` (PB) vs `<=` (DEV, LMAB, CORE).
2. "Little-endian" (PB) vs "natural/internal byte order" (LMAB/DEV) for the raw hash; LMAB itself notes these are not the same concept.
3. exponent "first byte" (LMAB, printed notation `1705dd01`) vs "last byte" (PB/DEV/WIKI, raw header bytes).
4. coefficient (LMAB, PB) vs significand (DEV) vs unnamed (WIKI).
5. difficulty_1_target: bdiff `0xffff·2^208` (PB, Core) vs pdiff (WIKI, `2^224 - 1`).
6. `calculate_new_bits` in PB: the template requires MAX_TARGET, the answer does not do it.
7. Small exponent (<=3) is not covered in PB/LMAB/WIKI (present in CORE and the DEV table).

## URL
- https://learnmeabitcoin.com/technical/block/ (block and header structure, field byte order)
- https://learnmeabitcoin.com/technical/block/bits/
- https://learnmeabitcoin.com/technical/block/nonce/
- https://learnmeabitcoin.com/technical/mining/target/
- https://learnmeabitcoin.com/beginners/guide/difficulty/
- https://learnmeabitcoin.com/technical/general/byte-order/
- https://github.com/jimmysong/programmingbitcoin/blob/master/ch09.asciidoc
- https://github.com/jimmysong/programmingbitcoin/blob/master/code-ch09/answers.py
- https://github.com/jimmysong/programmingbitcoin/blob/master/code-ch09/helper.py
- https://github.com/jimmysong/programmingbitcoin/blob/master/code-ch09/block.py
- https://en.bitcoin.it/wiki/Difficulty
- https://developer.bitcoin.org/reference/block_chain.html
- https://github.com/bitcoin/bitcoin/blob/master/src/arith_uint256.cpp
- https://github.com/bitcoin/bitcoin/blob/master/src/pow.cpp
