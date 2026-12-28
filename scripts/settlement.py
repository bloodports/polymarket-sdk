"""Poll initial fills via a fake signed account transport. No commands."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from polymarket._internal.actions.orders import settlement
from polymarket.clients.async_secure import AsyncSecureClient
from polymarket.errors import (
    RequestRejectedError, TimeoutError, TransactionFailedError, UnexpectedResponseError, UserInputError,
)
from polymarket.models.clob.api_key import ApiKeyCreds
from polymarket.models.clob.order_response import AcceptedOrder

ADDRESS = "0x" + "0" * 39 + "1"
CREDS = ApiKeyCreds(apiKey="fixture", secret="dGVzdC1zZWNyZXQ=", passphrase="mock")
TRADE = json.loads(Path("fixtures/settlement_record.json").read_text())


async def run(row):
    pages = list(row["pages"])
    now = 0

    def send(request):
        nonlocal now
        url = request.url
        assert request.method == "GET" and url.host == "clob.polymarket.com"
        if url.path == "/auth/api-keys":
            return httpx.Response(200, json={"apiKeys": [CREDS.key]})
        assert url.path == "/data/trades" and request.headers["poly_api_key"] == CREDS.key
        page = pages.pop(0)
        assert page["id"] == url.params["id"]
        if not pages:
            now += 0.01
        if "body" in page:
            return httpx.Response(page.get("status", 200), json=page["body"])
        return httpx.Response(200, json=dict(next_cursor="LTE=", limit=10, count=len(page["items"]),
                                             data=[{**TRADE, **v} for v in page["items"]]))

    init = httpx.AsyncClient.__init__

    def offline(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(send)
        init(self, *args, **kwargs)

    v = row["order"]
    order = AcceptedOrder(ok=v["ok"], order_id=v["orderId"], status=v["status"],
                          making_amount=v["makingAmount"], taking_amount=v["takingAmount"],
                          trade_ids=v["tradeIds"], transactions_hashes=v["transactionsHashes"])
    args = {"timeout_s": row["params"]["timeoutMs"] / 1000} if row["params"] else {}
    signer = SimpleNamespace(address=ADDRESS)
    with patch.object(httpx.AsyncClient, "__init__", offline), \
            patch.object(settlement, "time", SimpleNamespace(monotonic=lambda: now)), \
            patch("polymarket.clients.async_secure.Account.from_key", return_value=signer):
        s = await AsyncSecureClient.create(private_key="unused", wallet=ADDRESS, credentials=CREDS)
        async with s:
            try:
                hashes = await s.wait_for_order_fill_settlement(order, **args)
                return " ".join(["ok", *(str(h) for h in hashes)])
            except TransactionFailedError:
                return "failed"
            except UserInputError:
                return "invalid"
            except UnexpectedResponseError:
                return "schema"
            except RequestRejectedError as err:
                return f"api {err.status}"
            except TimeoutError as err:
                return "timeout " + str(err).split(": ")[-1]
            finally:
                assert len(pages) == (1 if row["scenario"] == "future status" else 0)


async def main():
    for row in json.loads(Path("fixtures/settlement.json").read_text()):
        print(row["operation"], await run(row))


asyncio.run(main())
