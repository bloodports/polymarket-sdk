"""Run public methods with the transport replaced, keeping official parsers and pagination."""
import asyncio
from calendar import timegm
from decimal import Decimal
import json
from json import loads as parse_body
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import cursor_bridge
from polymarket.clients.async_public import AsyncPublicClient
from polymarket.errors import UnexpectedResponseError
from polymarket.models.perps.position_snapshots import PerpsPositionSnapshotFill


def millis(dt):
    return timegm(dt.utctimetuple()) * 1_000 + dt.microsecond // 1_000


def ticker(t):
    return t.symbol, t.mark_price, t.funding_rate, t.open_price, t.volume_24h


PROJECT = {
    "fetchPerpsInstruments": lambda i: (i[0].category, i[0].symbol, i[0].risk_tiers[0].max_leverage, millis(i[0].ui_live_time)),
    "fetchPerpsFees": lambda f: (f[0].category, f[0].taker_fee_rate, f[0].tiers[0].maker_fee_rate),
    "fetchPerpsTicker": ticker,
    "fetchPerpsTickers": lambda t: ticker(t[0]),
    "fetchPerpsBook": lambda b: (b.sequence, b.bids[0].price, b.asks[0].quantity),
    "listPerpsCandles": lambda c: (millis(c[0].timestamp), c[0].open, c[0].close, c[0].volume, c[0].trades),
    "listPerpsFundingHistory": lambda h: (millis(h[0].timestamp), h[0].funding_rate, millis(h[1].timestamp), h[1].funding_rate),
    "listPerpsTrades": lambda t: (t[0].trade_id, t[0].price, t[0].quantity, t[1].trade_id, millis(t[1].timestamp)),
    "fetchPerpsBuilderStatus": lambda b: (b.registered, b.enabled, b.admission_enabled, b.max_fee_rate),
    "fetchPerpsRegistration": lambda r: (r,),
    "fetchPerpsPositionSnapshots": lambda p: (p.history[0].trade_id, p.history[0].snapshot.entry_price, p.history[0].snapshot.pnl),
}


def fmt(x):
    if isinstance(x, Decimal):
        return format(x, "f")
    if isinstance(x, bool):
        return str(x).lower()
    return str(x)


class Replay:
    def __init__(self, requests, malformed):
        self.requests = list(requests)
        self.malformed = malformed

    async def get_json(self, path, *, params=None):
        row = self.requests.pop(0)
        url = urlsplit(row["target"])
        assert "body" not in row and url.path == path
        actual = {k: [str(v)] for k, v in (params or {}).items() if v is not None}
        assert actual == parse_qs(url.query), (actual, url.query)
        return {} if self.malformed else row["response"]

    async def post_json(self, path, *, json):
        row = self.requests.pop(0)
        assert path == row["target"] and json == parse_body(row["body"])
        return {} if self.malformed else row["response"]


def snake(s):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", s).lower()


async def run(row, malformed):
    replay = Replay(row["requests"], malformed)
    client = SimpleNamespace(_ctx=SimpleNamespace(perps=replay))
    method = getattr(AsyncPublicClient, snake(row["operation"]))
    params = {snake(k): v for k, v in row["params"].items()}
    if "history_fills" in params:
        params["history_fills"] = [
            PerpsPositionSnapshotFill(**{snake(k): v for k, v in f.items()}) for f in params["history_fills"]
        ]
    result = method(client, **params)
    if row["operation"].startswith("list"):
        value = [item async for page in cursor_bridge.pages(result, row["operation"]) for item in page.items]
    else:
        value = await result
    assert not replay.requests
    return value


async def main():
    for row in json.loads(Path("fixtures/perps_info.json").read_text()):
        op = row["operation"]
        value = await run(row, False)
        if "--fields" in sys.argv:
            if op not in ["fetchPerpsRegistration"]:
                model = value[0] if isinstance(value, (tuple, list)) else value
                print(json.dumps({"operation": op, "value": model.model_dump(mode="json")}))
            continue
        text = " ".join(map(fmt, PROJECT[op](value)))
        assert text == row["expected"], (op, text)
        try:
            await run(row, True)
        except UnexpectedResponseError:
            pass
        else:
            raise AssertionError(f"{op} accepted a malformed response")
        print(op, text)


if __name__ == "__main__":
    asyncio.run(main())
    cursor_bridge.consumed()
