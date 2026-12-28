"""Cross-check retry subsets, pending indexes and pre-emption on the asynchronous session."""
import asyncio
import json
from pathlib import Path
import sys
from unittest.mock import patch

from polymarket.errors import (
    PerpsCancelRetryError, RequestRejectedError, TransportError, UnexpectedResponseError, UserInputError,
)
from polymarket.models.perps.requests import PerpsCancelRetryOptions
from perps_oracle import snake
from session_socket import replay, unpack


def failure(error):
    if isinstance(error, asyncio.CancelledError):
        return "cancelled"
    if isinstance(error, UserInputError):
        return "invalid"
    if isinstance(error, RequestRejectedError):
        return "rejected"
    if isinstance(error, UnexpectedResponseError):
        return "schema"
    if isinstance(error, TransportError) and "unexpected response" in str(error):
        return "schema"
    raise error


def item(v):
    value = v.model_dump(mode="json")
    return " ".join("-" if value.get(k) is None else str(value[k])
                    for k in ("status", "order_id", "client_order_id", "error"))


async def dispatch(s, conn, row):
    p = unpack(row["params"])
    signal = p.pop("signal", None)
    try:
        retry = p.get("retry")
        if isinstance(retry, dict):
            p["retry"] = PerpsCancelRetryOptions(max_attempts=retry.get("maxAttempts", 4),
                                                 max_elapsed_s=retry.get("maxElapsedMs", 2000) / 1000)
        task = asyncio.create_task(getattr(s, snake(row["operation"]))(**p))
        if signal == "aborted":
            task.cancel()

        def delay(*_, **kwargs):
            if signal == "after":
                task.cancel()
            return 0.099 if row.get("hold") else 0

        with patch("polymarket._internal.perps_session.jittered_backoff", side_effect=delay):
            result = await task
        values = result if isinstance(result, tuple) else (result,)
        text = " | ".join(map(item, values))
    except PerpsCancelRetryError as error:
        values = error.results
        suffix = " interrupted " + failure(error.__cause__) + " " + ",".join(map(str, error.pending_indexes))
        text = " | ".join(map(item, values)) + suffix
    except (Exception, asyncio.CancelledError) as error:
        values, text = (), failure(error)
    return "/".join(conn.hashes) or "-", values, text


async def main():
    for row in json.loads(Path("fixtures/session_cancel.json").read_text()):
        (digest, values, text), _ = await replay(row, dispatch)
        if "--fields" in sys.argv:
            if row.get("compareFields"):
                assert values
                for item_value in values:
                    print(json.dumps({"operation": row["operation"], "value": item_value.model_dump(mode="json")}))
        else:
            print(row["operation"], digest, text)


asyncio.run(main())
