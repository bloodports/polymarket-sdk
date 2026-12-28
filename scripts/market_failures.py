"""Replay schema and HTTP failures through Python's public async client."""
import asyncio
import json
from pathlib import Path
import re
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
from polymarket.clients.async_public import AsyncPublicClient
from polymarket.errors import InsufficientLiquidityError, RequestRejectedError, UnexpectedResponseError
from polymarket.models.clob import PriceRequest

CASES = json.loads(Path("fixtures/data.json").read_text())
for item in json.loads(Path("fixtures/community.json").read_text()):
    if item["api"] == "data":
        CASES.append({**item, "paging": True})
for item in json.loads(Path("fixtures/wire.json").read_text()):
    op = item["operation"]
    params = {"token_id": "7"} if item["body"] is None else {"token_ids": ["7"]}
    if op == "fetchPrices":
        params = {"requests": [PriceRequest(token_id="7", side="BUY")]}
    if op == "fetchPrice":
        params["side"] = "BUY"
    CASES.append({**item, "params": params})
CASES.append(dict(operation="estimateMarketPrice", api="clob", target="/book?token_id=7",
                  params=dict(token_id="7", side="BUY", amount="1")))


def normalized(query):
    values = parse_qs(query)
    for name in ("condition_id", "conditionId"):
        if name in values:
            values["condition"] = values.pop(name)
    return values


def snake(key):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", key).lower()


def arguments(op, params):
    args = {snake(k): v for k, v in params.items()}
    if args.get("window") == "full":
        del args["window"]
        args["full_history"] = True
    elif isinstance(args.get("window"), dict):
        args.update(args.pop("window"))
    if op == "listActivity":
        args["activity_types"] = args.pop("type")
    for key in ("event_id", "event_ids"):
        if key in args:
            args[key] = list(map(int, args[key]))
    return args


async def run(client, row):
    op = row["operation"]
    case = next(c for c in CASES if c["operation"] == op)
    name = {"fetchOpenInterest": "get_open_interests", "fetchBuilderVolume": "get_builder_volumes"}.get(
        op, snake(op).replace("fetch_", "get_"))
    args = arguments(op, case["params"])
    calls = 0

    async def send(_, request, **kwargs):
        nonlocal calls
        calls += 1
        expected = urlsplit(case["target"])
        host = "clob.polymarket.com" if case.get("api") == "clob" else "data-api.polymarket.com"
        assert request.url.host == host and request.url.path == expected.path
        assert request.method == ("POST" if case.get("body") else "GET")
        if case.get("body"):
            assert json.loads(request.content) == case["body"]
        assert normalized(request.url.query.decode()) == normalized(expected.query), (op, request.url, expected)
        return httpx.Response(row.get("status", 200), content=json.dumps(row["body"]),
                              headers={"content-type": "application/json"}, request=request)

    try:
        with patch.object(httpx.AsyncClient, "send", send):
            action = getattr(client, name)(**args)
            await (action.first_page() if case.get("paging") else action)
        return "accepted"
    except InsufficientLiquidityError:
        return "illiquid"
    except UnexpectedResponseError:
        return "schema"
    except RequestRejectedError as err:
        return f"api {err.status}"
    finally:
        assert calls == 1


async def main():
    async with AsyncPublicClient() as client:
        for row in json.loads(Path("fixtures/market_failures.json").read_text()):
            print(row["operation"], await run(client, row))


asyncio.run(main())
