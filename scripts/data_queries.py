"""Capture the actual Data HTTP requests dispatched by AsyncPublicClient."""
import asyncio
from datetime import datetime
import json
from pathlib import Path
import re
from unittest.mock import patch
from urllib.parse import quote, urlencode

import httpx
import cursor_bridge
from polymarket.clients.async_public import AsyncPublicClient
from polymarket.errors import UserInputError

FIXTURES = json.loads(Path("fixtures/data.json").read_text())


def snake(key):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", key).lower()


def arguments(op, params):
    args = {snake(k): v for k, v in params.items()}
    if args.get("window") == "full":
        del args["window"]
        args["full_history"] = True
    elif isinstance(args.get("window"), dict):
        args.update(args.pop("window"))
    if op == "listActivity" and "type" in args:
        args["activity_types"] = args.pop("type")
    for key in ("event_id", "event_ids"):
        if key in args:
            args[key] = list(map(int, args[key]))
    return args


async def replay(client, row):
    op, params = row["operation"], row["params"]
    name = {"fetchOpenInterest": "get_open_interests", "fetchBuilderVolume": "get_builder_volumes"}.get(
        op, snake(op).replace("fetch_", "get_"))
    args = arguments(op, params)
    case = next(c for c in FIXTURES if c["operation"] == op)
    requests = []

    async def send(_, request, **kwargs):
        url = request.url
        assert request.method == "GET" and url.host == "data-api.polymarket.com"
        params = [("condition" if k in ("condition_id", "conditionId") else k, v)
                  for k, v in url.params.multi_items()]
        query = urlencode(sorted(params, key=lambda p: p[0]), quote_via=quote)
        requests.append(url.raw_path.split(b"?")[0].decode() + ("?" + query if query else ""))
        body = case["response"]
        if len(requests) > 1 or "as_of" in args:
            body = {**body, "pagination": {**body["pagination"], "has_more": False, "next_cursor": None}}
        return httpx.Response(200, json=body, request=request)

    try:
        with patch.object(httpx.AsyncClient, "send", send):
            action = getattr(client, name)(**args)
            first = await (action.first_page() if case.get("paging") else action)
            if row.get("resume"):
                assert first.next_cursor
                last = await action.from_cursor(cursor_bridge.checkpoint(op, first.next_cursor)).first_page()
                assert not last.has_more
        assert len(requests) == (2 if row.get("resume") else 1)
        return " ".join(requests)
    except UserInputError:
        assert not requests
        return "invalid"


async def main():
    async with AsyncPublicClient() as client:
        for row in json.loads(Path("fixtures/data_queries.json").read_text()):
            print(row["operation"], await replay(client, row))


class FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls.fromtimestamp(1711296000, tz=tz)


with patch("polymarket._internal.actions.data.datetime", FixedClock):
    asyncio.run(main())
