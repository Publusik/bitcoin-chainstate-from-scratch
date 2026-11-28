from tx_class import Transaction
from block_class import Block


REG_TEST_HALVING = 150
REAL_HALVING = 210_000

MAINNET_GENESIS = bytes.fromhex("000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f")[::-1]
REGTEST_GENESIS = bytes.fromhex("0f9188f13cb7b2c71f2a335e3a4fc328bf5beb436012afca590b1a11466e2206")[::-1]

def is_coinbase(transaction: Transaction) -> bool:
    if ((len(transaction.tx_ins) == 1)) and (transaction.tx_ins[0][0] == bytes(32)) and (transaction.tx_ins[0][1] == 0xffffffff):
        return True
    return False


def can_be_spent_from_utxo(transaction_key: tuple, utxo: dict, to_delete_set: set, to_add_dict: dict, height: int) -> bool:
    if transaction_key in to_add_dict:
        if (to_add_dict[transaction_key][3] == 1) and ((to_add_dict[transaction_key][2] + 100) > height):
            raise ValueError(f"immature coinbase output, wait for: {(to_add_dict[transaction_key][2] + 100) - height} new blocks to spend it properly")
        return False
    elif transaction_key in to_delete_set:
        raise ValueError(f"output is already spent in this block")
    elif transaction_key in utxo:
        if (utxo[transaction_key][3] == 1) and ((utxo[transaction_key][2] + 100) > height):
            raise ValueError(f"immature coinbase output, wait for: {(utxo[transaction_key][2] + 100) - height} new blocks to spend it properly")
        return True
    else:
        raise KeyError(f"there is no such output")


def apply_transaction(utxo: dict, transaction: Transaction, height: int, to_delete_set: set, to_add_dict: dict) -> int:
    if (len(transaction.tx_ins) == 0) or (len(transaction.tx_outs) == 0):
        raise ValueError(f"no inputs or outputs")

    if is_coinbase(transaction):
        txid = transaction.txid

        for vout in range(len(transaction.tx_outs)):
            if ((txid, vout) in utxo) or ((txid, vout) in to_add_dict):
                raise ValueError(f"this transaction is already in UTXO")
            if transaction.tx_outs[vout][1][:1] == b"\x6a":
                continue
            to_add_dict[(txid, vout)] = (transaction.tx_outs[vout][0], transaction.tx_outs[vout][1], height, 1)
        return 0
    # coinbase is simple: it only adds outputs and removes nothing.
    # a regular transaction both spends and creates outputs.
    else:
        in_sum = 0
        for vin in range(len(transaction.tx_ins)):
            in_to_delete = (transaction.tx_ins[vin][0], transaction.tx_ins[vin][1])
            if can_be_spent_from_utxo(in_to_delete, utxo, to_delete_set, to_add_dict, height):
                to_delete_set.add(in_to_delete)
                in_sum += utxo[in_to_delete][0]
            else:
                in_sum += to_add_dict[in_to_delete][0]
                del to_add_dict[in_to_delete]


        outs_sum = 0
        txid = transaction.txid
        for vout in range(len(transaction.tx_outs)):
            if ((txid, vout) in utxo) or ((txid, vout) in to_add_dict):
                raise ValueError(f"this transaction is already in UTXO, impossible to create")
            outs_sum += transaction.tx_outs[vout][0]
            if transaction.tx_outs[vout][1][:1] == b"\x6a":
                continue
            else:
                to_add_dict[(txid, vout)] = (transaction.tx_outs[vout][0], transaction.tx_outs[vout][1], height, 0)


        if not in_sum >= outs_sum:
            raise ValueError(f"out amount is bigger than in amount")
        return in_sum - outs_sum  # transaction fee in satoshi


def apply_block(utxo: dict, txs: list[Transaction], height: int, halving_interval: int = REAL_HALVING) -> dict:
    if len(txs) == 0:
        raise ValueError(f"given 0 transactions")
    if not is_coinbase(txs[0]):
        raise ValueError(f"first transaction must be coinbase")
    for hopefully_not_coinbase in txs[1:]:
        if is_coinbase(hopefully_not_coinbase):
            raise ValueError(f"there is at least 2 coinbase transactions")
    to_delete_set = set()
    to_add_dict = dict()
    max_coinbase_amount = (50 * 100_000_000) >> (height // halving_interval)
    for transaction in txs:
        max_coinbase_amount += apply_transaction(utxo, transaction, height, to_delete_set, to_add_dict)
    if common := to_delete_set & to_add_dict.keys():
        raise ValueError(f"impossible to create a proper diff, {common}")

    diff = {k: None for k in to_add_dict.keys()}
    real_coinbase_amount = 0
    for outs in txs[0].tx_outs:
        real_coinbase_amount += outs[0]
    if real_coinbase_amount > max_coinbase_amount:
        raise ValueError(f"summary coinbase amount is too big: {real_coinbase_amount}\nwhen must be not bigger than {max_coinbase_amount}")
    for key in to_delete_set:
        diff[key] = utxo[key]
        del utxo[key]
    utxo.update(to_add_dict)

    return diff

def disconnect_block(utxo: dict, diff: dict) -> None:
    to_del = []
    to_add = {}
    for k, v in diff.items():
        if v is None:
            if k not in utxo:
                raise ValueError(f"output that must be here is not found")
            else:
                to_del.append(k)

        else:
            if k in utxo:
                raise ValueError(f"there is a tx that couldn't be here")
            else:
                to_add[k] = v

    for key in to_del:
        del utxo[key]
    for k, v in to_add.items():
        utxo[k] = v

class ChainState():
    diff_block_length = 288
    def __init__(self, genesis_hash: bytes = MAINNET_GENESIS, halving_interval: int = REAL_HALVING) -> None:
        self.utxo = {}
        self.tip = genesis_hash
        self.halving_interval = halving_interval
        self.height = 0
        self.undo = {}


    def connect(self, header: Block, txs: list[Transaction]) -> dict:
        h = header.hash()
        if not header.prev_block_hash == self.tip:
            raise ValueError(f"new block is not connected with a chain tip")
        if not header.merkle_root_matches([t.txid for t in txs]):
            raise ValueError(f"merkle root does not match to transactions inside block")
        if h in self.undo:
            raise ValueError(f"block is already in the undo storage")
        diff = apply_block(self.utxo, txs, self.height+1, self.halving_interval)
        self.tip = h
        self.height += 1
        self._store_undo(h, diff)
        return diff

    def disconnect(self, header: Block) -> None:
        h = header.hash()
        if self.height == 0:
            raise ValueError(f"cannot revert genesis")
        if not h == self.tip:
            raise ValueError(f"cannot disconnect block that is not a chain tip")
        if h not in self.undo:
            raise KeyError(f"block hash is NOT FOUND in diff dictionary")
        disconnect_block(self.utxo, self.undo[h])
        self.tip = header.prev_block_hash
        self.height -= 1
        del self.undo[h]

    def _store_undo(self, h: bytes, diff_from_connect: dict) -> None:
        self.undo[h] = diff_from_connect
        while len(self.undo) > self.diff_block_length:
            oldest = next(iter(self.undo))
            del self.undo[oldest]
