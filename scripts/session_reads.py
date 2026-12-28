"""Replay authenticated account reads and a notification receipt in process."""
import asyncio
from calendar import timegm
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, urlsplit

import httpx
from polymarket._internal.perps_session import PerpsSession
from polymarket.clients._transport import AsyncTransport
from polymarket.errors import RequestRejectedError, UnexpectedResponseError
from polymarket.models.perps.credentials import PerpsCredentials
from polymarket.models.perps.position_snapshots import PerpsPositionSnapshotFill

CREDENTIALS = PerpsCredentials(
    proxy="0x" + "0" * 39 + "3", private_key="unused", secret="stub only",
    expires_at=datetime(2100, 1, 1, tzinfo=timezone.utc),
)
BASE = "https://fixture.invalid"


def millis(dt):
    return timegm(dt.utctimetuple()) * 1_000 + dt.microsecond // 1_000


def order(rows):
    o = rows[0]
    return o.id, o.status, o.price, o.resting_quantity


PROJECT = {
    "fetchBalances": lambda b: (b[0].asset, b[0].balance, b[0].value),
    "fetchPortfolio": lambda p: (p.positions[0].size, p.positions[0].unrealized_pnl, p.margin.available_order_margin, p.withdrawable),
    "fetchStats": lambda x: (x.volume_7d, x.taker_volume_7d, x.entity_id),
    "fetchAccountConfig": lambda c: (c[0].instrument_id, c[0].leverage, c[0].cross),
    "fetchOpenOrders": order,
    "fetchOrders": order,
    "fetchAutoCancelStatus": lambda s: (s.triggered, s.daily_limit, millis(s.next_reset)),
    "fetchTwaps": lambda t: (t[0].twap_id, t[0].quantity, t[0].interval_ms),
    "fetchChases": lambda c: (c[0].chase_id, c[0].quantity, c[0].reprices),
    "fetchPositionSnapshots": lambda f: (f.history[0].trade_id, f.history[0].snapshot.pnl_percent, f.history[0].snapshot.leverage),
    "listFills": lambda f: (f[0].trade_id, f[0].total_fee, f[0].pnl),
    "listNotifications": lambda n: (n[0].notification.id, millis(n[0].timestamp)),
    "fetchUnreadNotificationsCount": lambda n: (n,),
    "markNotificationsRead": lambda _: ("ok",),
    "fetchBuilderApprovals": lambda a: (a[0].max_fee_rate, a[0].approval_version),
    "listBuilderEarnings": lambda e: (e[0].earning_id, e[0].total_fee, e[0].builder_fee),
    "fetchBuilderEarningsSummary": lambda s: (s.assets[0].builder_fee, s.trader_count, s.active_approval_count),
    "listFundingPayments": lambda p: (p[0].id, p[0].funding, millis(p[0].timestamp)),
    "listDeposits": lambda d: (d[0].amount, d[0].status),
    "listWithdrawals": lambda w: (w[0].withdrawal_id, w[0].amount, w[0].fee, w[0].status),
    "listInternalTransfers": lambda t: (t[0].transfer_id, t[0].amount, t[0].direction),
    "listEquityHistory": lambda e: (millis(e[1].timestamp), e[1].equity),
    "listPnlHistory": lambda p: (millis(p[0].timestamp), p[0].pnl),
}


def fmt(x):
    if isinstance(x, Decimal):
        return format(x, "f")
    if isinstance(x, bool):
        return str(x).lower()
    return str(x)


def snake(s):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", s).lower()


async def run(row, fault=None):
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
        if not requests:
            if fault == "schema":
                return httpx.Response(200, json={})
            if fault == "api 422":
                return httpx.Response(422, json={"error": "invalid request"})
            if fault == "rejected":
                return httpx.Response(200, json={"status": "err", "error": "refused"})
        return httpx.Response(200, json=item["response"])

    session = PerpsSession(chain_id=137, credentials=CREDENTIALS, rest_url=BASE, ws_url="wss://fixture.invalid")
    op = row["operation"]
    params = {snake(k): v for k, v in row["params"].items()}
    if "history_fills" in params:
        params["history_fills"] = [
            PerpsPositionSnapshotFill(**{snake(k): v for k, v in f.items()}) for f in params["history_fills"]
        ]
    await session._api.close()
    async with httpx.AsyncClient(base_url=BASE, transport=httpx.MockTransport(fetch)) as client:
        session._api = AsyncTransport(base_url=BASE, client=client, header_resolver=session._resolve_auth_headers)
        try:
            if op == "fetchUnreadNotificationsCount":
                # The Python SDK exposes unread counts on its notification page.
                result = (await session.list_notifications(limit=1).first_page()).unread
            else:
                value = getattr(session, snake(op))(**params)
                result = (await value.first_page()).items if op.startswith("list") else await value
            assert not requests
            return result
        finally:
            await session.close()


async def main():
    for row in json.loads(Path("fixtures/session_reads.json").read_text()):
        op = row["operation"]
        value = await run(row)
        if "--fields" in sys.argv:
            if op not in ["markNotificationsRead","fetchUnreadNotificationsCount"]:
                selected = value if op == "listNotifications" else [value[0] if isinstance(value, (tuple, list)) else value]
                for model in selected:
                    print(json.dumps({"operation": op, "value": model.model_dump(mode="json")}))
            continue
        text = " ".join(map(fmt, PROJECT[op](value)))
        assert text == row["expected"], (op, text)
        for failure in row["failures"]:
            try:
                await run(row, failure)
            except UnexpectedResponseError:
                assert failure == "schema"
            except RequestRejectedError as exc:
                assert (failure, exc.status) in {("api 422", 422), ("rejected", 200)}
            else:
                raise AssertionError(f"{op} accepted {failure}")
        print(op, " | ".join([text, *row["failures"]]))


if __name__ == "__main__":
    asyncio.run(main())
