"""Exercise grouped entries, exits, partial acknowledgements and ID generation offline."""
import asyncio
from dataclasses import asdict
import json
from pathlib import Path
import sys
from unittest.mock import patch

from polymarket.errors import (
    RequestRejectedError, TimeoutError as SDKTimeoutError, TransportError, UnexpectedResponseError, UserInputError,
)
from polymarket.models.perps.requests import (
    PerpsOrderRequest, PerpsPositionTpSlTrigger, PerpsPositionTrailingStop, PerpsTpSlTrigger, PerpsTrailingStop,
)
from perps_oracle import STAMP, snake
from session_socket import replay, unpack


async def dispatch(s, conn, row):
    op, params = row["operation"], unpack(row["params"])
    try:
        if op == "postOrders":
            params["orders"] = [PerpsOrderRequest(**unpack(o)) for o in params["orders"]]
        for key in ("take_profit", "stop_loss"):
            if key in params:
                args = unpack(params[key])
                if op == "placePositionTpSl":
                    model = PerpsPositionTrailingStop if "trailing_bps" in args else PerpsPositionTpSlTrigger
                else:
                    model = PerpsTrailingStop if "trailing_bps" in args else PerpsTpSlTrigger
                params[key] = model(**args)
        return await getattr(s, snake(op))(**params)
    except IndexError:
        if row["scenario"] != "missing target":
            raise
        return "index"
    except UserInputError:
        return "invalid"
    except RequestRejectedError:
        return "rejected"
    except SDKTimeoutError as error:
        assert "event wait timed out" in str(error)
        return "timeout"
    except UnexpectedResponseError:
        return "schema"
    except TransportError as error:
        assert "unexpected response" in str(error)
        return "schema"


def payloads(op, result):
    if op == "postOrders":
        return [v.model_dump(mode="json") for v in result]
    if op == "placeOrder":
        return [{"order": result.order.model_dump(mode="json"), "tp_sl": asdict(result.tp_sl) if result.tp_sl else None}]
    return [{"tp_sl": asdict(result)}]


def summary(op, result):
    if isinstance(result, str):
        return result
    if op == "postOrders":
        return " | ".join(" ".join("-" if v.get(k) is None else str(v[k])
                                   for k in ("status", "order_id", "client_order_id", "error"))
                          for v in payloads(op, result)) or "empty"
    exits = result.tp_sl if op == "placeOrder" else result
    fields = [exits.take_profit.order_id if exits and exits.take_profit else "-",
              exits.stop_loss.order_id if exits and exits.stop_loss else "-"]
    if op == "placeOrder":
        fields[:0] = [result.order.id, result.order.client_order_id, result.order.status]
    return " ".join(map(str, fields))


async def main():
    model = "--fields" in sys.argv
    for row in json.loads(Path("fixtures/session_orders.json").read_text()):
        if model and not row.get("compareFields"):
            continue
        op = row["operation"]
        with patch("polymarket.models.perps.requests.time.time_ns", return_value=STAMP * 1_000_000), \
                patch("polymarket._internal.actions.perps.trading.secrets.token_hex", return_value="af" * 16):
            result, digest = await replay(row, dispatch)
        if model:
            for value in payloads(op, result):
                print(json.dumps({"operation": op, "value": value}))
        else:
            print(op, digest or "-", summary(op, result))


asyncio.run(main())
