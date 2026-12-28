"""Cross-check each discriminator with the async client's model parser."""
import asyncio
import json
from pathlib import Path
from unittest.mock import patch

import httpx
from polymarket.clients.async_public import AsyncPublicClient
from polymarket.errors import UnexpectedResponseError


def project(v):
    item = v.model_dump(mode="json")
    values = (item.get("type"), item.get("condition_id") or item.get("event_id"),
              item.get("position_id") or item.get("asset_id"), item.get("side"), item.get("price"),
              item.get("shares"), item.get("amount"), item.get("is_combo"))
    return " ".join("-" if x is None else str(x).lower() if isinstance(x, bool) else str(x) for x in values)


async def replay(client, body):
    calls = 0

    async def send(_, request, **kwargs):
        nonlocal calls
        calls += 1
        assert request.method == "GET" and request.url.path == "/v2/activity"
        pagination = dict(limit=100, offset=0, has_more=False, next_cursor=None)
        return httpx.Response(200, json=dict(data=[body], pagination=pagination), request=request)

    try:
        with patch.object(httpx.AsyncClient, "send", send):
            page = await client.list_activity(user=body["proxy_wallet"]).first_page()
            return project(page.items[0])
    except UnexpectedResponseError:
        return "schema"
    finally:
        assert calls == 1


async def main():
    async with AsyncPublicClient() as client:
        for row in json.loads(Path("fixtures/activity.json").read_text()):
            print(row["operation"], await replay(client, row["body"]))


asyncio.run(main())
