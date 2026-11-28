"""Thin wrapper around bitcoin-cli for the regtest scripts.

Configure with environment variables:
  BITCOIN_CLI      path to bitcoin-cli          (default: "bitcoin-cli" from PATH)
  BITCOIN_DATADIR  datadir of the regtest node  (required; its bitcoin.conf must contain regtest=1)
"""
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

_CLI = os.environ.get("BITCOIN_CLI", "bitcoin-cli")
_DATADIR = os.environ.get("BITCOIN_DATADIR")
if not _DATADIR:
    sys.exit("set BITCOIN_DATADIR to the datadir of a running regtest node")


def cli(*args, wallet: str | None = None) -> str:
    cmd = [_CLI, f"-datadir={_DATADIR}"]
    if wallet:
        cmd.append(f"-rpcwallet={wallet}")
    return subprocess.check_output(cmd + [str(a) for a in args], text=True).strip()


def cli_json(*args, wallet: str | None = None):
    return json.loads(cli(*args, wallet=wallet))
