"""Bitcoin transaction: parse (legacy and SegWit) <-> serialize (without witness, as used for txid).
Also: scriptPubKey classification and P2PKH address <-> hash160 (Base58Check). Notes: docs/tx_sources.md
"""

from block_class import sha256d

ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
ALPHABET_INDEX = {char: i for i, char in enumerate(ALPHABET)}

class Transaction():
    initial_parse_rules = {"version": 4, #int little
                          "prev_txid": 32, #bytes
                          "vout": 4, #int little
                          "sequence": 4, #int little
                          "amount": 8, #int little
                          "locktime": 4} #int little

    # Layout of inputs and outputs (plain lists):
    # tx_ins[i]  = [prev_txid: bytes(32), vout: int, scriptSig: bytes, sequence: int]
    #                    0                    1            2               3
    # tx_outs[i] = [amount: int (satoshi), scriptPubKey: bytes]
    #                    0                      1

    def __init__(self, version: int, tx_ins: list[list],
                 tx_outs: list[list], locktime: int, tx_witnesses = None):
        self.version = version
        self.tx_ins = tx_ins
        self.tx_outs = tx_outs
        self.witnesses = tx_witnesses if tx_witnesses is not None else []
        self.locktime = locktime
        pass

    @classmethod
    def read_bytes_move_pointer(cls, pointer: list[int], bytes_to_read: int, bytes_string: bytes) -> bytes:
        if pointer[0] + bytes_to_read > len(bytes_string):
            raise ValueError("Unexpected end of data")
        output_bytes = bytes_string[pointer[0]:pointer[0]+bytes_to_read]
        pointer[0] = pointer[0] + bytes_to_read
        return output_bytes

    @classmethod
    def uncompact_size(cls, pointer: list[int], bytes_string: bytes) -> int:
        N_in = int.from_bytes(cls.read_bytes_move_pointer(pointer, 1, bytes_string))
        if N_in > 252:
            N_in = int.from_bytes(cls.read_bytes_move_pointer(pointer, 2**(N_in-252), bytes_string), "little")
        return N_in

    @classmethod
    def parse(cls, raw: bytes) -> 'Transaction':
        pointer = [0]
        tx = cls.parse_from(raw, pointer)
        if not pointer[0] == len(raw):
            raise ValueError(f"parsing failed: unparsed bytes left at the end")
        return tx

    @classmethod
    def parse_from(cls, raw: bytes, pointer: list[int]) -> 'Transaction':
        version = int.from_bytes(cls.read_bytes_move_pointer(pointer, cls.initial_parse_rules["version"], raw),"little")
        N_in = cls.uncompact_size(pointer, raw)
        is_segwit = False
        if N_in == 0:  # zero inputs here means the SegWit marker
            if int.from_bytes(cls.read_bytes_move_pointer(pointer, 1, raw), "little") == 1:
                N_in = cls.uncompact_size(pointer, raw)
                is_segwit = True
            else:
                raise ValueError(f"SegWit marker but no SegWit flag")
        tx_ins = []
        for i in range(N_in):
            prev_txid = cls.read_bytes_move_pointer(pointer, cls.initial_parse_rules["prev_txid"], raw)
            vout = int.from_bytes(cls.read_bytes_move_pointer(pointer, cls.initial_parse_rules["vout"], raw), "little")
            scriptSig_len = cls.uncompact_size(pointer, raw)
            scriptSig = cls.read_bytes_move_pointer(pointer, scriptSig_len, raw)
            sequence = int.from_bytes(cls.read_bytes_move_pointer(pointer, cls.initial_parse_rules["sequence"], raw), "little")
            tx_ins.append([prev_txid, vout, scriptSig, sequence])
        N_out = cls.uncompact_size(pointer, raw)
        tx_outs = []
        for i in range(N_out):
            amount = int.from_bytes(cls.read_bytes_move_pointer(pointer, cls.initial_parse_rules["amount"], raw), "little")
            scriptPubKey_len = cls.uncompact_size(pointer, raw)
            scriptPubKey = cls.read_bytes_move_pointer(pointer, scriptPubKey_len, raw)
            tx_outs.append([amount, scriptPubKey])
        tx_witnesses = []
        if is_segwit:
            for i in range(N_in):
                n_witnesses = cls.uncompact_size(pointer, raw)
                inner_witnesses_list = []
                for j in range(n_witnesses):
                    witness_len = cls.uncompact_size(pointer, raw)
                    witness = cls.read_bytes_move_pointer(pointer, witness_len, raw)
                    inner_witnesses_list.append(witness)
                tx_witnesses.append(inner_witnesses_list)
        locktime = int.from_bytes(cls.read_bytes_move_pointer(pointer, cls.initial_parse_rules["locktime"], raw), "little")

        return cls(version=version, tx_ins=tx_ins,
                tx_outs=tx_outs, locktime=locktime, tx_witnesses = tx_witnesses)


    @classmethod
    def from_hex(cls, tx_hex: str) -> 'Transaction':
        if type(tx_hex) is not str:
            raise TypeError(f"str required, got: {type(tx_hex)}")
        return cls.parse(bytes.fromhex(tx_hex))

    def __transaction_length_to_bytes(self, length: int) -> bytes:
        if length > 252:
            bits = length.bit_length()
            bytes_needed, first_byte = (2, 253) if bits <= 16 else (4, 254) if bits <= 32 else (8, 255)
            return first_byte.to_bytes(1) + length.to_bytes(bytes_needed, "little")
        else:
            return length.to_bytes(1)

    def serialize(self) -> bytes:
        result = []
        result.append((self.version).to_bytes(self.initial_parse_rules["version"], "little"))
        result.append(self.__transaction_length_to_bytes(len(self.tx_ins)))
        for ts_in in range(len(self.tx_ins)):
            result.append(self.tx_ins[ts_in][0]) #prev_txid
            result.append((self.tx_ins[ts_in][1]).to_bytes(self.initial_parse_rules["vout"], "little")) #vout
            result.append(self.__transaction_length_to_bytes(len(self.tx_ins[ts_in][2])))
            result.append(self.tx_ins[ts_in][2]) #scriptSig
            result.append((self.tx_ins[ts_in][3]).to_bytes(self.initial_parse_rules["sequence"], "little")) #sequence

        result.append(self.__transaction_length_to_bytes(len(self.tx_outs)))
        for ts_out in range(len(self.tx_outs)):
            result.append((self.tx_outs[ts_out][0]).to_bytes(self.initial_parse_rules["amount"],"little")) #amount
            result.append(self.__transaction_length_to_bytes(len(self.tx_outs[ts_out][1])))
            result.append(self.tx_outs[ts_out][1]) #scriptPubKey
        result.append((self.locktime).to_bytes(self.initial_parse_rules["locktime"], "little"))

        return b''.join(result)

    @property
    def txid(self):
        return sha256d(self.serialize())


def _require_bytes(value: bytes):
    if type(value) is not bytes:
        raise TypeError(f"bytes required, got {type(value).__name__}")

def __verify(to_check: bytes, bytes_len: int):
    _require_bytes(to_check)
    if len(to_check) != bytes_len:
        raise ValueError(f"expected {bytes_len} bytes, got {len(to_check)}")

def parse_script_pubkey(scriptPK: bytes) -> tuple[str, bytes]:
    # plain pattern matching; a table of rules would scale better
    _require_bytes(scriptPK)
    if (len(scriptPK) == 67) and (scriptPK[0] == 65) and (scriptPK[-1] == 172):

        script = scriptPK[1:-1]
        return ("p2pk", script)

    if (len(scriptPK) == 35) and (scriptPK[0] == 33) and (scriptPK[-1] == 172):
        script = scriptPK[1:-1]
        return ("p2pk", script)

    if (len(scriptPK) == 25) and (scriptPK[0] == 118) and (scriptPK[1] == 169) and (scriptPK[-1] == 172) and (scriptPK[-2] == 136):
        if scriptPK[2] == 20:
            script = scriptPK[3:-2]
            return ("p2pkh", script)
        else:
            return ("unknown", scriptPK)

    return ("unknown", scriptPK)

def hash160_to_address(hash160: bytes) -> str:
    __verify(hash160, 20)
    version = b"\x00"
    control_sum = sha256d(version + hash160)
    to_interpret = version + hash160 + (control_sum[:4])
    to_interpret_int = int.from_bytes(to_interpret, "big")
    list_to_base58 = []
    while to_interpret_int > 0:
        list_to_base58.append(to_interpret_int%58)
        to_interpret_int //= 58

    list_to_base58 = [ALPHABET[i] for i in list_to_base58][::-1]
    pointer = 0
    while to_interpret[pointer] == 0:
        pointer += 1
    result = "".join(list_to_base58)
    return ("1" * pointer) + result

def __verify_script_from_address(address: bytes):
    _require_bytes(address)
    if not address[0] == 0:
        raise ValueError(f"address does not start with version byte 0x00")


def address_to_hash160(address: str) -> bytes:

    n = 0
    for i in address:
        try:
            n = n * 58 + ALPHABET_INDEX[i]
        except KeyError:
            raise ValueError(f"char {i!r} is not in BASE58 alphabet") from None
    if n.bit_length() > 200:
        raise ValueError(f"address is too long")
    result = n.to_bytes(25, "big")
    __verify_script_from_address(result)
    leading_zeros = len(result) - len(result.lstrip(b"\x00"))
    ones_in_address = len(address) - len(address.lstrip("1"))
    if leading_zeros != ones_in_address:
        raise ValueError(f"amount of leading ones in address is not the same as zero bytes after interpretation")


    cool_hash = sha256d(result[:21])[:4]
    if result[21:] != cool_hash:
        raise ValueError(f"checksum does not match")
    return result[1:21]
