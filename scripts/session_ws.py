"""Run signed commands through the real Python session with an in-memory connection."""
import asyncio
from calendar import timegm
import json
from pathlib import Path

import httpx
from polymarket._internal.perps_session import PerpsSession
from polymarket.clients._transport import AsyncTransport
from polymarket.errors import TransportError, UnexpectedResponseError
from polymarket.models.perps.builders import PerpsBuilderAttribution
from polymarket.models.perps.requests import PerpsLeverageUpdate, PerpsOrderRequest, PerpsPositionTpSlTrigger
from perps_oracle import BASE, CREDENTIALS, offline_signer, snake

CHANNELS = ["balances", "portfolio", "orders", "fills", "funding", "deposits", "withdrawals", "notifications", "tpsl"]


class Connection:
    def __init__(self, row, malformed, check):
        self.row, self.malformed, self.check = row, malformed, check
        self.closes = self.calls = self.reads = 0

    async def connect(self, *, url, on_message, **kwargs):
        assert url == "wss://fixture.invalid"
        self.emit = on_message

    async def close(self):
        self.closes += 1

    def fetch(self, request):
        self.reads += 1
        assert request.method == "GET"
        assert str(request.url) == BASE + "/v1/account/portfolio"
        return httpx.Response(200, json=self.row["portfolio"])

    async def send(self, frame):
        self.calls += 1
        idx = self.calls
        row = self.row
        if idx == 1:
            args = {"proxy": CREDENTIALS.proxy, "secret": CREDENTIALS.secret}
            assert frame == {"id": 1, "req": "post", "op": {"type": "auth", "args": args}}
            self.emit({"id": 1, "data": {"status": "ok"}})
        elif idx == 2:
            assert frame == {"id": 2, "req": "sub", "chs": CHANNELS}
            self.emit({"id": 2, "data": [{"status": "ok"}]})
        else:
            assert idx == 3 and frame["id"] == idx and frame["req"] == "post"
            self.hash = self.check(frame, row)
            if row.get("before"):
                self.emit(row["event"])
            self.emit({"id": idx, "data": {} if self.malformed else row["response"]})
            if "event" in row and not row.get("before"):
                self.emit(row["event"])
        return True


def unpack(item):
    return {snake(k): v for k, v in item.items()}


async def dispatch(s, conn, row):
    op, p = row["operation"], unpack(row["params"])
    if op == "connect":
        return "ready"
    if op == "credentials":
        return f"{s.credentials.proxy} {timegm(s.credentials.expires_at.utctimetuple()) * 1000}"
    if op == "builder_attribution":
        b = s.builder_attribution
        return f"{b.address} {b.fee_rate}"
    if op in ("closed", "close"):
        before = s.closed
        await s.close()
        return f"{before} {s.closed}".lower() if op == "closed" else str(conn.closes)
    if op == "postOrders":
        p["orders"] = [PerpsOrderRequest(**unpack(o)) for o in p["orders"]]
    if op == "placePositionTpSl":
        p["take_profit"] = PerpsPositionTpSlTrigger(**unpack(p["take_profit"]))
    if op == "updateLeverages":
        p["updates"] = [PerpsLeverageUpdate(**unpack(o)) for o in p["updates"]]
    # The generic command APIs are TS-specific. Use Python's typed margin
    # action and event iterator for the corresponding request and update.
    name = "update_margin" if op.startswith("execute") else snake(op)
    v = await getattr(s, name)(**p)
    if op == "executeCommandWithEvent":
        event = await asyncio.wait_for(anext(s), timeout=1)
        return f"ok {event.payload.id}"
    fields = {
        "cancelOrder": lambda: [v.order_id],
        "cancelOrders": lambda: [v[0].order_id, v[1].error],
        "updateLeverage": lambda: [v.instrument_id, v.leverage, str(v.cross_margin).lower()],
        "updateLeverages": lambda: [v[0].instrument_id, v[0].leverage, v[1].instrument_id, v[1].error],
        "executeCommand": lambda: ["ok"],
        "updateMargin": lambda: ["ok"],
        "postOrders": lambda: [v[0].order_id, v[1].error],
        "placeOrder": lambda: [v.order.id, v.order.filled_quantity],
        "placePositionTpSl": lambda: [v.take_profit.order_id],
    }[op]()
    return " ".join(map(str, fields))


async def run(row, malformed):
    p = row["params"]
    builder = None
    if row["operation"] == "builder_attribution":
        builder = PerpsBuilderAttribution(address=p["builderAddress"], fee_rate=p["feeRate"])
    s = PerpsSession(chain_id=137, credentials=CREDENTIALS, rest_url=BASE, ws_url="wss://fixture.invalid",
                     builder_attribution=builder)
    await s._api.close()
    with offline_signer() as check:
        conn = s._connection = Connection(row, malformed, check)
        async with httpx.AsyncClient(base_url=BASE, transport=httpx.MockTransport(conn.fetch)) as client:
            s._api = AsyncTransport(base_url=BASE, client=client, header_resolver=s._resolve_auth_headers)
            try:
                await s.open()
                assert not s.closed
                text = await dispatch(s, conn, row)
                assert text == row["expected"], text
                return f"{conn.hash} {text}" if "wire" in row else text
            finally:
                await s.close()
                assert s.closed and conn.closes == 1
                assert conn.calls == (3 if "wire" in row else 2)
                assert conn.reads == int("portfolio" in row)


async def main():
    for row in json.loads(Path("fixtures/session_ws.json").read_text()):
        result = await run(row, False)
        if "wire" in row:
            try:
                await run(row, True)
            except UnexpectedResponseError:
                pass
            except TransportError as error:
                assert "unexpected response" in str(error)
            else:
                raise AssertionError(f"{row['operation']} accepted a malformed response")
        print(row["operation"], result)


asyncio.run(main())
