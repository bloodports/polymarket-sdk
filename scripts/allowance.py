"""Verify allowance recovery order without an RPC endpoint or private key."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlencode

import httpx
from clob_replay import ADDRESS, CREDS, snake
from polymarket.clients.async_secure import AsyncSecureClient
from polymarket.errors import RequestRejectedError, UnexpectedResponseError

CONTEXT = json.loads(Path("fixtures/trading_context.json").read_text())
HASH = "0x" + "aa" * 32


class FailedReceipt(Exception):
    pass


async def run(row):
    events = []
    signs = posts = 0
    fixtures = {q["path"]: q["response"] for q in row.get("context", CONTEXT)}

    def sign(*, full_message):
        nonlocal signs
        assert full_message["primaryType"] == "Order"
        signs += 1
        return SimpleNamespace(signature=bytes.fromhex("ab" * 64 + "1b"))

    async def wait():
        events.append("wait")
        if row.get("failReceipt"):
            raise FailedReceipt()
        return SimpleNamespace(transaction_hash=HASH)

    async def capture(*, chain_id, call, **kwargs):
        assert chain_id == 137
        events.append(f"send/{call.to.lower()}/{call.data.lower()}/{call.value}")
        return SimpleNamespace(transaction_hash=HASH, wait=wait)

    def send(request):
        nonlocal posts
        url = request.url
        assert url.host == "clob.polymarket.com"
        if url.path == "/auth/api-keys":
            return httpx.Response(200, json={"apiKeys": [CREDS.key]})
        path = url.raw_path.decode()
        if path in fixtures and request.method == "GET":
            return httpx.Response(200, json=fixtures[path])
        assert request.headers["poly_api_key"] == CREDS.key
        if url.path == "/order":
            posts += 1
            assert request.method == "POST" and posts <= 2
            events.append("post#" + request.headers["poly_signature"])
            status = row.get("status", 400) if posts == 1 else row.get("retryStatus", 200)
            if status != 200:
                return httpx.Response(status, json={"error": row.get("message", "allowance is not enough")})
            return httpx.Response(200, json=dict(orderID="o", success=True, status="live",
                                                  makingAmount="", takingAmount="", errorMsg=""))
        assert request.method == "GET" and request.headers["poly_signature"]
        events.append(url.path + "?" + urlencode(sorted(url.params.multi_items())))
        if url.path == "/balance-allowance/update":
            return httpx.Response(row.get("refresh", 200), json={})
        assert url.path == "/balance-allowance"
        return httpx.Response(row.get("balanceStatus", 200),
                              json=dict(balance="100000000", allowances=row.get("allowances", {})))

    init = httpx.AsyncClient.__init__

    def offline(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(send)
        init(self, *args, **kwargs)

    signer = SimpleNamespace(address=ADDRESS, sign_typed_data=sign)
    with patch("time.time", return_value=1700000000), patch.object(httpx.AsyncClient, "__init__", offline), \
            patch("polymarket.clients.async_secure.Account.from_key", return_value=signer), \
            patch("polymarket.clients.async_secure.broadcast_eoa_call", capture), \
            patch("polymarket._internal.actions.orders.orders.secrets.randbits", return_value=42):
        s = await AsyncSecureClient.create(private_key="unused", wallet=ADDRESS, credentials=CREDS)
        async with s:
            try:
                result = await getattr(s, snake(row["operation"]))(**{snake(k): v for k, v in row["params"].items()})
                assert result.ok
                events.append(result.status)
            except FailedReceipt:
                events.append("failed")
            except RequestRejectedError as err:
                events.append(f"api{err.status}")
            except UnexpectedResponseError:
                events.append("schema")
    assert signs == 1
    return " ".join(events)


async def main():
    for row in json.loads(Path("fixtures/allowance.json").read_text()):
        print(row["operation"], await run(row))


asyncio.run(main())
