import hashlib


# ---- helpers (not about a block, so outside the class) ----

def sha256d(b: bytes) -> bytes:
    """Double SHA-256. Input and output are raw bytes."""
    first_sha = hashlib.sha256(b).digest()
    return hashlib.sha256(first_sha).digest()


def display(raw: bytes) -> str:
    """Raw bytes -> string as shown in block explorers. Only for display / comparison with an explorer."""
    return raw[::-1].hex()

def count_target(bits: bytes) -> int:
    coef = int.from_bytes(bits[:3], "little")
    exp = bits[3]
    return coef * 256**(exp-3)

def target_to_bits(target: int) -> bytes:
    a = target.to_bytes(32, "big")
    a_stripped = a.lstrip(b"\x00")
    exp = len(a_stripped)
    coef_before_check = a_stripped[:3]
    if coef_before_check[0] < 0x80:
        return coef_before_check[::-1] + exp.to_bytes()
    else:
        coef_after_check = b"\x00" + coef_before_check[:2]
        return coef_after_check[::-1] + (exp + 1).to_bytes()


    
def calculate_parent_hash(left_node: bytes, right_node: bytes) -> bytes:  # output is raw bytes, not hex: everything is kept in bytes
    
    if (type(left_node) is not bytes) or (type(right_node) is not bytes):
        raise TypeError(f"function requires both arguments to be {bytes.__name__}, but left_node is: {type(left_node).__name__}. and right_node is {type(right_node).__name__} ")
    elif len(left_node) != 32 or len(right_node) != 32:
        raise ValueError(f"both arguments must be exactly 32 bytes but given left_node is: {len(left_node)} and right_node is {len(right_node)}")

    id_payload = left_node + right_node
    return sha256d(id_payload)

def _check_hashes(list_with_hashes: list[bytes]):
    if len(list_with_hashes) == 0:
        raise ValueError(f"must be at least one transaction but given 0")
    for hash in list_with_hashes:
        if type(hash) is not bytes:
            raise TypeError(f"function requires data type: {bytes.__name__} but given: {type(hash).__name__}")
        if len(hash) != 32:
            raise ValueError(f"hash must be exactly 32 bytes, but given: {len(hash)}") 

def create_transaction_tree(txids:list[bytes]) -> list[list[bytes]]:
    _check_hashes(txids)
    tree = [list(txids)]
    
    level = 0
    while len(tree[-1]) > 1:
        next_level = []
        if len(tree[level]) % 2 != 0:
            tree[level].append(tree[level][-1])
        for i in range(len(tree[level]) // 2):
            next_level.append(calculate_parent_hash(tree[level][i*2], tree[level][(i*2)+1]))
        tree.append(next_level)
        level += 1

    return tree
    


def calculate_merkle_root(txids: list[bytes]) -> bytes:
    return create_transaction_tree(txids)[-1][0]

def merkle_proof_node(txids: list, index: int) -> list[bytes]:
    if not 0 <= index < len(txids):
        raise ValueError(f"index must be in range {0, len(txids)}, but given: {index}")
    tree = create_transaction_tree(txids)
    new_id = index
    neighbour_id = []
    tree.pop()
    for i in range(len(tree)):
        if new_id % 2 == 0:
            neighbour_id.append(new_id + 1)
        else:
            neighbour_id.append(new_id - 1)
        new_id //= 2

    neighbour_hashes = [hash[neighbour_id[i]] for i, hash in enumerate(tree)]
    return neighbour_hashes

def verify_merkle_proof(txid: bytes, index: int, proof: list[bytes], merkle_root: bytes) -> bool:
    _check_hashes([txid, merkle_root, *proof])

    h = txid
    new_index = index
    for i in range(len(proof)):
        if new_index % 2 == 0:
            h = calculate_parent_hash(h, proof[i])
        else:
            h = calculate_parent_hash(proof[i], h)
        new_index //= 2

    return merkle_root == h
    


# ---- block ----

class Block:
    # field offsets in BYTES (not hex characters)
    header_rules = {"version": (0, 4),
                    "prev block hash": (4, 36),
                    "merkle root": (36, 68),
                    "time": (68, 72),
                    "bits": (72, 76),
                    "nonce": (76, 80)}
    HEADER_LEN = 80

    BIGGEST_TARGET_IN_BYTES = b"\xff\xff\x00\x1d"

    # Only two kinds of values inside:
    #   int   - numbers: version, time, nonce (already read as little-endian)
    #   bytes - raw bytes as in the header: prev_block_hash, merkle_root, bits
    def __init__(self, version: int, prev_block_hash: bytes, merkle_root: bytes,
                 time: int, bits: bytes, nonce: int) -> None:
        for name, value in (("version", version), ("time", time), ("nonce", nonce)):
            if type(value) is not int:
                raise TypeError(f"{name}: int required, got {type(value).__name__}")
            if not 0 <= value < 2**32:
                raise ValueError(f"{name}: number does not fit into 4 bytes: {value}")

        for name, value, length in (("prev_block_hash", prev_block_hash, 32),
                                    ("merkle_root", merkle_root, 32),
                                    ("bits", bits, 4)):
            if type(value) is not bytes:
                raise TypeError(f"{name}: bytes required, got {type(value).__name__}")
            if len(value) != length:
                raise ValueError(f"{name}: {length} bytes required, got {len(value)}")

        self.version = version
        self.prev_block_hash = prev_block_hash
        self.merkle_root = merkle_root
        self.time = time
        self.bits = bits
        self.nonce = nonce

    @classmethod
    def parse(cls, raw: bytes) -> "Block":
        """80 raw header bytes -> Block. Little-endian is read HERE, exactly once."""
        if type(raw) is not bytes:
            raise TypeError(f"bytes required, got {type(raw).__name__}")
        if len(raw) != cls.HEADER_LEN:
            raise ValueError(f"header must be {cls.HEADER_LEN} bytes, got {len(raw)}")

        def field(name: str) -> bytes:
            start, end = cls.header_rules[name]
            return raw[start:end]

        return cls(version=int.from_bytes(field("version"), "little"),
                   prev_block_hash=field("prev block hash"),
                   merkle_root=field("merkle root"),
                   time=int.from_bytes(field("time"), "little"),
                   bits=field("bits"),
                   nonce=int.from_bytes(field("nonce"), "little"))

    @classmethod
    def from_hex(cls, header_hex: str) -> "Block":
        """The only place that accepts hex: raw header bytes written as hex."""
        if type(header_hex) is not str:
            raise TypeError(f"str required, got {type(header_hex).__name__}")
        return cls.parse(bytes.fromhex(header_hex))  # malformed hex -> ValueError by itself

    def serialize(self) -> bytes:
        """Block -> 80 raw bytes (inverse of parse)."""
        return (self.version.to_bytes(4, "little")
                + self.prev_block_hash
                + self.merkle_root
                + self.time.to_bytes(4, "little")
                + self.bits
                + self.nonce.to_bytes(4, "little"))

    def hash(self) -> bytes:
        """Block hash, raw bytes. Computed every time: change the nonce -> new hash."""
        return sha256d(self.serialize())

    @property
    def bits_exp(self) -> int:
        """Exponent: the last raw byte of bits (indexing bytes gives an int)."""
        return self.bits[3]

    @property
    def bits_coef(self) -> int:
        """Coefficient: the first three raw bytes of bits, read as little-endian."""
        return int.from_bytes(self.bits[:3], "little")

    @property
    def target(self) -> int:
        """Target: derived from coefficient and exponent (coef * 256^(exp-3))."""
        return count_target(self.bits)

    @property
    def difficulty(self) -> float:
        return count_target(self.BIGGEST_TARGET_IN_BYTES) / self.target
        
    def job_is_done(self) -> bool:
        return int.from_bytes(self.hash(), "little") <= self.target

    def merkle_root_matches(self, txids: list[bytes]) -> bool:
        return calculate_merkle_root(txids) == self.merkle_root
    
    def contains_tx(self, txid: bytes, index: int, proof: list[bytes]) -> bool:
        return verify_merkle_proof(txid, index, proof, self.merkle_root) 


def bits_recalculate(first_block: Block, last_block: Block) -> bytes:
    time_diff = last_block.time - first_block.time
    TWO_WEEKS_IN_SEC = 1_209_600

    if time_diff*4 < TWO_WEEKS_IN_SEC:
        time_diff = TWO_WEEKS_IN_SEC//4
    elif time_diff > TWO_WEEKS_IN_SEC*4:
        time_diff = TWO_WEEKS_IN_SEC*4

    prev_target = first_block.target
    new_target = prev_target * time_diff // TWO_WEEKS_IN_SEC
    return target_to_bits(new_target)
