"""Capture the actual Data HTTP requests dispatched by AsyncPublicClient."""
import asyncio
import json
from pathlib import Path
import re
from unittest.mock import patch
from urllib.parse import quote, urlencode

import httpx
import cursor_bridge
from polymarket.clients.async_public import AsyncPublicClient
from polymarket.errors import RequestRejectedError, UnexpectedResponseError, UserInputError

FIXTURES = json.loads(Path("fixtures/community.json").read_text())


def snake(key):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", key).lower()


async def replay(client, row):
    op = row["operation"]
    args = {snake(k): v for k, v in row["params"].items()}
    cursor = args.pop("cursor", None)
    case = next(c for c in FIXTURES if c["operation"] == op)
    clob = case["api"] == "clob"
    requests = []

    async def send(_, request, **kwargs):
        url = request.url
        assert request.method == "GET"
        assert url.host == ("clob.polymarket.com" if clob else "data-api.polymarket.com")
        query = urlencode(sorted(url.params.multi_items(), key=lambda p: p[0]), quote_via=quote)
        requests.append(url.raw_path.split(b"?")[0].decode() + ("?" + query if query else ""))
        assert len(requests) <= (2 if row.get("resume") else 1)
        body = row.get("body", case["response"])
        if row.get("resume") and len(requests) == 1:
            if clob:
                body = {**body, "next_cursor": "new+"}
            else:
                body = {**body, "pagination": {**body["pagination"], "limit": 2,
                                                "has_more": True, "next_cursor": "new+"}}
        return httpx.Response(row.get("status", 200), json=body, request=request)

    try:
        with patch.object(httpx.AsyncClient, "send", send):
            action = getattr(client, snake(op))(**args)
            first = await (action.from_cursor(cursor) if cursor else action).first_page()
            if row.get("resume"):
                assert first.next_cursor
                last = await action.from_cursor(cursor_bridge.checkpoint(op, first.next_cursor)).first_page()
                assert not last.has_more
        assert len(requests) == (2 if row.get("resume") else 1)
        return " ".join(requests)
    except UserInputError:
        assert not requests
        return "invalid"
    except UnexpectedResponseError:
        return "schema"
    except RequestRejectedError as err:
        return f"api {err.status}"


async def main():
    async with AsyncPublicClient() as client:
        for row in json.loads(Path("fixtures/portfolio_queries.json").read_text()):
            print(row["operation"], await replay(client, row))


asyncio.run(main())
