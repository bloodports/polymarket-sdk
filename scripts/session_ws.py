"""Run signed commands through the real Python session with an in-memory connection."""
import asyncio
from calendar import timegm
import json
from pathlib import Path

from polymarket.errors import TransportError, UnexpectedResponseError
from polymarket.models.perps.requests import PerpsLeverageUpdate, PerpsOrderRequest, PerpsPositionTpSlTrigger
from perps_oracle import snake
from session_socket import replay, unpack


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
    text, digest = await replay(row, dispatch, malformed)
    assert text == row["expected"], text
    return f"{digest} {text}" if digest else text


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
