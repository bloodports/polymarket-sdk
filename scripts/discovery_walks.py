"""Use the pinned Python paginator and the same drain routine as to_arrow."""
import asyncio
import json
from pathlib import Path
import re
from unittest.mock import patch

import httpx
from polymarket.clients.async_public import AsyncPublicClient
from polymarket.pagination import _drain_async_paginator

ADDRESS = "0x" + "1" * 40
ROUTES = {
    "listTags": "/tags", "listSeries": "/series", "listTeams": "/teams",
    "listMarketClarifications": "/market-clarifications",
    "listCommentsByUserAddress": "/comments/user_address/" + ADDRESS,
    "search": "/public-search",
}


async def replay(client, row):
    op = row["operation"]
    method = re.sub(r"(?<!^)(?=[A-Z])", "_", op).lower()
    search = op == "search"
    args = {"q": "sport"} if search else {"address": ADDRESS} if op == "listCommentsByUserAddress" else {}
    calls = 0

    async def send(_, request, **kwargs):
        nonlocal calls
        url = request.url
        assert request.method == "GET" and url.host == "gamma-api.polymarket.com"
        assert url.path == ROUTES[op]
        expected = ({"q": "sport", "limit_per_type": "2", "page": str(calls + 1)}
                    if search else {"limit": "2", "offset": str(calls * 2)})
        assert dict(url.params) == expected
        assert calls <= row["repeat"]
        body = row["first"] if calls < row["repeat"] else row["tail"]
        calls += 1
        return httpx.Response(200, json=body, request=request)

    with patch.object(httpx.AsyncClient, "send", send):
        pages = getattr(client, method)(**args, page_size=2)
        values, truncated, depth = await _drain_async_paginator(pages, row["limit"])
    last = "-"
    if values:
        item = values[-1]
        last = f"{len(item.events)}/{len(item.tags)}/{len(item.profiles)}" if search else item.id
    end = "depth" if depth else "items" if truncated else "skipped" if row["limit"] == 0 else "complete"
    print(op, calls, len(values), last, end)


async def main():
    async with AsyncPublicClient() as client:
        for row in json.loads(Path("fixtures/discovery_walks.json").read_text()):
            await replay(client, row)


asyncio.run(main())
