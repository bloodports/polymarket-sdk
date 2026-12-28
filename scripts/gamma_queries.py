"""Capture the actual Gamma HTTP requests dispatched by AsyncPublicClient."""
import asyncio
import json
from pathlib import Path
import re
from unittest.mock import patch
from urllib.parse import quote, urlencode

import httpx
import cursor_bridge
from polymarket.clients.async_public import AsyncPublicClient
from polymarket.errors import UserInputError

FIXTURES = json.loads(Path("fixtures/gamma.json").read_text())


def snake(key):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", key).lower()


async def replay(client, row):
    op, params = row["operation"], row["params"]
    name = snake(op).replace("fetch_", "get_")
    if name == "get_comments_by_id":
        name = "get_comment_thread"
    args = {snake(k): v for k, v in params.items()}
    for key in ("market_id", "event_id", "question_id", "provider_id"):
        if key in args:
            args[key + "s"] = args.pop(key)
    if name == "list_market_clarifications":
        # These two options are TypeScript-only.
        args.pop("state", None)
        args.pop("show_in_frontend", None)
    case = next((c for c in FIXTURES["cases"] if c["operation"] == op), row)
    sample = row.get("first") or FIXTURES["payloads"][case["payload"]]
    if case.get("paging") == "offset" and "first" not in row:
        sample = [sample[0]] * params["pageSize"]
    requests = []

    async def send(_, request, **kwargs):
        url = request.url
        host = "combos-rfq-api.polymarket.com" if op == "listComboMarkets" else "gamma-api.polymarket.com"
        assert request.method == "GET" and url.host == host
        query = urlencode(sorted(url.params.multi_items(), key=lambda p: p[0]), quote_via=quote)
        requests.append(url.raw_path.split(b"?")[0].decode() + ("?" + query if query else ""))
        body = sample
        if len(requests) > 1:
            body = {"keyset": {case["payload"]: []}, "search": {}, "offset": []}[case["paging"]]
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
        for row in json.loads(Path("fixtures/gamma_queries.json").read_text()):
            print(row["operation"], await replay(client, row))


asyncio.run(main())
