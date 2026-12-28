"""Replay schema and HTTP failures through Python's public async client."""
import asyncio
import json
from pathlib import Path
import re
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
from polymarket.clients.async_public import AsyncPublicClient
from polymarket.errors import RequestRejectedError, UnexpectedResponseError

CASES = json.loads(Path("fixtures/gamma.json").read_text())["cases"]

for fixture in json.loads(Path("fixtures/community.json").read_text()):
    CASES.append({**fixture, "paging": fixture["page"] != "single"})


def snake(key):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", key).lower()


async def run(client, row):
    op = row["operation"]
    case = next(c for c in CASES if c["operation"] == op)
    name = snake(op).replace("fetch_", "get_").replace("list_sports", "get_sports")
    if op == "fetchCommentsById":
        name = "get_comment_thread"
    args = {snake(k): v for k, v in case["params"].items()}
    for key in ("market_id", "provider_id"):
        if key in args:
            args[key + "s"] = args.pop(key)
    calls = 0

    async def send(_, request, **kwargs):
        nonlocal calls
        calls += 1
        expected = urlsplit(case["target"])
        host = "combos-rfq-api.polymarket.com" if op == "listComboMarkets" else "gamma-api.polymarket.com"
        assert request.method == "GET" and request.url.host == host
        assert request.url.path == expected.path
        assert parse_qs(request.url.query.decode()) == parse_qs(expected.query)
        return httpx.Response(row.get("status", 200), content=json.dumps(row["body"]),
                              headers={"content-type": "application/json"}, request=request)

    try:
        with patch.object(httpx.AsyncClient, "send", send):
            action = getattr(client, name)(**args)
            v = await (action.first_page() if case.get("paging") else action)
        if v is None:
            return "absent"
        if op == "fetchCommentsById":
            return f"items {len(v)}"
        if op in ("listMarkets", "listEvents", "listComboMarkets", "listComments", "listCommentsByUserAddress"):
            return f"items {len(v.items)} {str(v.has_more).lower()}"
        if op == "fetchEvent":
            return f"markets {len(v.markets)}"
        if op == "fetchMarket":
            return f"market {v.outcomes.yes.label} {v.outcomes.no.token_id or '-'}"
        return "accepted"
    except UnexpectedResponseError:
        return "schema"
    except RequestRejectedError as err:
        return f"api {err.status}"
    finally:
        assert calls == 1


async def main():
    async with AsyncPublicClient() as client:
        for row in json.loads(Path("fixtures/gamma_failures.json").read_text()):
            print(row["operation"], await run(client, row))


asyncio.run(main())
