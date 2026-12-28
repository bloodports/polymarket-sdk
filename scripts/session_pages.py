"""Consume the corresponding private account iterators in process."""
import asyncio
from calendar import timegm
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

import httpx
import cursor_bridge
from polymarket._internal.perps_session import PerpsSession
from polymarket.clients._transport import AsyncTransport
from polymarket.errors import UnexpectedResponseError, UserInputError
from polymarket.models.perps.credentials import PerpsCredentials
from polymarket.models.perps.notifications import PerpsNotificationEntry

CREDENTIALS = PerpsCredentials(
    proxy="0x" + "0" * 39 + "3", private_key="unused", secret="stub only",
    expires_at=datetime(2100, 1, 1, tzinfo=timezone.utc),
)
BASE = "https://fixture.invalid"


def millis(dt):
    return timegm(dt.utctimetuple()) * 1_000 + dt.microsecond // 1_000


PROJECT = {
    "listFills": lambda f: f.trade_id,
    "listNotifications": lambda n: n.notification.id,
    "listBuilderEarnings": lambda e: e.earning_id,
    "listFundingPayments": lambda p: p.id,
    "listDeposits": lambda d: d.amount,
    "listWithdrawals": lambda w: w.withdrawal_id,
    "listInternalTransfers": lambda t: t.transfer_id,
    "listEquityHistory": lambda e: millis(e.timestamp),
    "listPnlHistory": lambda p: millis(p.timestamp),
}


def snake(s):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", s).lower()


async def run(row, *, as_models=False):
    requests = list(row["requests"])

    def fetch(request):
        item = requests.pop(0)
        url = urlsplit(item["target"])
        assert request.url.path == url.path
        assert request.method == ("POST" if "body" in item else "GET")
        assert parse_qs(request.url.query.decode()) == parse_qs(url.query)
        if "body" in item:
            assert json.loads(request.content) == json.loads(item["body"])
        assert request.headers["POLYMARKET-PROXY"] == CREDENTIALS.proxy
        assert request.headers["POLYMARKET-SECRET"] == CREDENTIALS.secret
        return httpx.Response(200, json=item["response"])

    session = PerpsSession(chain_id=137, credentials=CREDENTIALS, rest_url=BASE, ws_url="wss://fixture.invalid")
    op = row["operation"]
    params = {snake(k): v for k, v in row["params"].items()}
    if "up_to" in params:
        entry = params["up_to"]
        params["up_to"] = PerpsNotificationEntry.model_validate({
            "ts": entry["timestamp"],
            "notification": {"id": entry["id"], "type": "liquidation_warning", "margin_type": "cross",
                             "mark_price": "80000.123", "affected_instruments": [1, 3]},
        })
    await session._api.close()
    async with httpx.AsyncClient(base_url=BASE, transport=httpx.MockTransport(fetch)) as client:
        session._api = AsyncTransport(base_url=BASE, client=client, header_resolver=session._resolve_auth_headers)
        try:
            if op == "markNotificationsRead":
                await session.mark_notifications_read(**params)
                return "ok"
            pages = []
            items = []
            async for page in cursor_bridge.pages(getattr(session, snake(op))(**params), op):
                if as_models:
                    items.extend(page.items)
                    continue
                pages.append(",".join(str(PROJECT[op](item)) for item in page.items) or "-")
            return items if as_models else "|".join(pages)
        except UnexpectedResponseError:
            return "pagination"
        except UserInputError:
            assert not row["requests"]
            return "invalid"
        finally:
            await session.close()
            assert not requests, op


async def main():
    for row in json.loads(Path("fixtures/session_pages.json").read_text()):
        print(row["operation"], await run(row))


if __name__ == "__main__":
    asyncio.run(main())
    cursor_bridge.consumed()
