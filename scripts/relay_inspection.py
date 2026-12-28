"""Reference the internal Python equivalents through memory-only transports."""
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

from polymarket._internal.actions.relayer.deployed import fetch_deployed_sync
from polymarket._internal.actions.relayer.gasless import submit_deposit_wallet_create_sync
from polymarket._internal.actions.relayer.nonce import fetch_execute_params_sync
from polymarket._internal.actions.relayer.poll import fetch_gasless_transaction_sync
from polymarket.errors import RequestRejectedError, UnexpectedResponseError
from polymarket.models.clob.relayer import RelayerTransactionType as Kind

ADDRESS = "0x" + "0" * 39 + "1"


def run(row):
    calls = []

    def respond(method, path):
        calls.append((method, path))
        if row["status"] >= 400:
            raise RequestRejectedError("fixture", status=row["status"])
        return row["body"]

    def get(path, params=None):
        return respond("GET", path + ("?" + urlencode(params) if params else ""))

    def post(path, json):
        assert json == row["wire"]
        return respond("POST", path)

    relay = SimpleNamespace(get_json=get, post_json=post)
    op, arg = row["operation"], row["arg"]
    try:
        if op == "fetchExecuteParams":
            p = fetch_execute_params_sync(relay, address=ADDRESS, type=Kind(arg))
            out = f"{p.address} {p.nonce}"
        elif op == "isWalletDeployed":
            kind = Kind.WALLET if arg == "DEPOSIT_WALLET" else None
            deployed = arg != "EOA" and fetch_deployed_sync(relay, address=ADDRESS, type=kind)
            out = str(deployed).lower()
        elif op == "fetchTransaction":
            t = fetch_gasless_transaction_sync(relay, transaction_id=arg)
            out = f"{t.transaction_id} {t.state.value} {t.transaction_hash or '-'} {t.error_msg or '-'}"
        elif op == "deployDepositWallet":
            cfg = SimpleNamespace(wallet_derivation=SimpleNamespace(deposit_wallet_factory=row["wire"]["to"]),
                                  relayer_max_polls=100, relayer_poll_frequency_ms=2000)
            ctx = SimpleNamespace(api_key="local", signer=SimpleNamespace(address=ADDRESS),
                                  relayer=relay, environment_config=cfg)
            h = submit_deposit_wallet_create_sync(ctx, metadata="Deploy Deposit Wallet")
            out = f"{h.transaction_id} {h.transaction_hash or '-'}"
        else:
            raise AssertionError(op)
    except UnexpectedResponseError:
        out = "schema"
    except RequestRejectedError as exc:
        out = f"rejected:{exc.status}"
    expected = [] if row["route"] == "-" else [("POST" if "wire" in row else "GET", row["route"])]
    assert calls == expected
    assert out == row["out"], (op, out, row["out"])
    print(op, arg, row["route"], out)


for case in json.loads(Path("fixtures/relay_inspection.json").read_text()):
    run(case)
