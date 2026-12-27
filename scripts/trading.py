"""Private order workflows use synthetic signatures and a closed-world HTTP transport."""
import asyncio
import json
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import patch

from eth_account.messages import encode_typed_data
from eth_utils.crypto import keccak
import httpx
from polymarket.clients.async_secure import AsyncSecureClient
from polymarket.models.clob.api_key import ApiKeyCreds
from polymarket.errors import (
    InsufficientLiquidityError, RequestRejectedError, TransactionFailedError,
    UnexpectedResponseError, UserInputError,
)

ADDRESS = "0x" + "0" * 39 + "1"
SIG = bytes.fromhex("ab" * 64 + "1b")
CREDS = ApiKeyCreds(apiKey="fixture", secret="dGVzdC1zZWNyZXQ=", passphrase="mock")
CONTEXT = {r["path"]: r["response"] for r in json.loads(Path("fixtures/trading_context.json").read_text())}


def snake(s):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", s).lower()


def project(r):
    return f"{r.order_id}/{r.status}" if r.ok else "rejected/" + r.message


async def run(row):
    op = row["operation"]
    writes, reads, signatures = [], [], []

    def sign(*, full_message):
        assert full_message["domain"]["chainId"] == 137
        assert full_message["primaryType"] == "Order"
        msg = encode_typed_data(full_message=full_message)
        signatures.append("0x" + keccak(b"\x19\x01" + msg.header + msg.body).hex())
        return SimpleNamespace(signature=SIG)

    def send(request):
        path = request.url.raw_path.decode()
        assert str(request.url) == "https://clob.polymarket.com" + path
        if path == "/auth/api-keys":
            return httpx.Response(200, json={"apiKeys": [CREDS.key]})
        if request.method == "GET":
            reads.append(path)
            return httpx.Response(200, json=CONTEXT[path])
        assert request.method == "POST"
        assert path == ("/orders" if op == "postOrders" else "/order")
        assert request.headers["POLY_API_KEY"] == CREDS.key
        writes.append(request.headers["POLY_SIGNATURE"])
        headers = {"Retry-After": row["header"]} if "header" in row else {}
        return httpx.Response(row.get("status", 200), headers=headers, json=row["response"])

    init = httpx.AsyncClient.__init__

    def offline(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(send)
        init(self, *args, **kwargs)

    signer = SimpleNamespace(address=ADDRESS, sign_typed_data=sign)
    with patch("time.time", return_value=1700000000), patch.object(httpx.AsyncClient, "__init__", offline), \
            patch("polymarket.clients.async_secure.Account.from_key", return_value=signer), \
            patch("polymarket._internal.actions.orders.orders.secrets.randbits", return_value=42):
        s = await AsyncSecureClient.create(private_key="unused", wallet=ADDRESS, credentials=CREDS)
        async with s:
            params = {snake(k): v for k, v in row["params"].items()}
            reason = None
            try:
                if op in ("postOrder", "postOrders"):
                    signed = await s.create_limit_order(**params)
                    v = await s.post_order(signed) if op == "postOrder" else await s.post_orders([signed, signed])
                elif op == "waitForOrderFillSettlement":
                    v = await s.wait_for_order_fill_settlement(await s.place_market_order(**params))
                else:
                    v = await getattr(s, snake(op))(**params)
            except InsufficientLiquidityError:
                reason = "depth"
            except UserInputError:
                reason = "input"
            except TransactionFailedError:
                reason = "failed"
            except UnexpectedResponseError:
                reason = "schema"
            except RequestRejectedError as exc:
                delay = "-" if exc.retry_after is None else f"{exc.retry_after:g}"
                reason = f"{exc.status} {exc.restriction or 'unknown'} {delay}"
            assert sorted(reads) == sorted(row["reads"]), reads
            assert len(writes) == int("response" in row)
            if reason:
                assert row.get("failure") and len(signatures) == len(writes)
                return " ".join(writes + [reason])
            if op == "get_builder_fee_rates":
                return f"{v.maker} {v.taker}"
            assert len(signatures) == 1
            if op.startswith("create"):
                return f"{signatures[0]} {v.order_type} {v.maker_amount} {v.taker_amount}"
            if op == "waitForOrderFillSettlement":
                return " ".join(writes + list(v))
            results = v if isinstance(v, tuple) else (v,)
            return " ".join(writes + list(map(project, results)))


async def main():
    for row in json.loads(Path("fixtures/trading.json").read_text()):
        print(row["operation"], await run(row))


asyncio.run(main())
