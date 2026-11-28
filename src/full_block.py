from block_class import Block
from tx_class import Transaction


def parse_full_block(raw: bytes) -> tuple[Block, list[Transaction]]:
    pointer = [0]
    block_header = Block.parse(Transaction.read_bytes_move_pointer(pointer, 80, raw))
    N_txs = Transaction.uncompact_size(pointer, raw)

    txs_list = [Transaction.parse_from(raw, pointer) for _ in range(N_txs)]

    if not pointer[0] == len(raw):
        raise ValueError(f"parsing failed: unparsed bytes left at the end")

    return (block_header, txs_list)

def full_block_from_hex(h: str) -> tuple[Block, list[Transaction]]:
    return parse_full_block(bytes.fromhex(h))
