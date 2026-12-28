"""Replay the same Perps errors through the async public client."""
import asyncio
import json
from pathlib import Path
import re
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
from polymarket.clients.async_public import AsyncPublicClient
from polymarket.errors import RequestRejectedError, UnexpectedResponseError, UserInputError
from polymarket.models.perps.position_snapshots import PerpsPositionSnapshotFill

SCRIPTS = json.loads(Path("fixtures/perps_info.json").read_text())


def snake(key):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", key).lower()


async def run(client, row):
    op = row["operation"]
    base = next(case for case in SCRIPTS if case["operation"] == op)
    visited = set()

    async def send(_, request, **kwargs):
        assert request.url.host == "api.perpetuals.polymarket.com"
        path = request.url.path
        assert path not in visited
        visited.add(path)
        if "params" in row:
            return httpx.Response(422, json={"error": "invalid input reached transport"}, request=request)
        step = next(s for s in base["requests"] if urlsplit(s["target"]).path == path)
        assert parse_qs(request.url.query.decode()) == parse_qs(urlsplit(step["target"]).query)
        assert request.method == ("POST" if "body" in step else "GET")
        if "body" in step:
            assert json.loads(request.content) == json.loads(step["body"])
        first = step is base["requests"][0]
        return httpx.Response(row.get("status", 200) if first else 200,
                              json=row["body"] if first else step["response"], request=request)

    try:
        args = {snake(k): v for k, v in row.get("params", base["params"]).items()}
        if "history_fills" in args:
            args["history_fills"] = [
                PerpsPositionSnapshotFill(**{snake(k): v for k, v in f.items()}) for f in args["history_fills"]
            ]
        with patch.object(httpx.AsyncClient, "send", send):
            action = getattr(client, snake(op))(**args)
            await (action.first_page() if op.startswith("list") else action)
        return "accepted"
    except UserInputError:
        assert not visited
        return "invalid"
    except UnexpectedResponseError:
        return "schema"
    except RequestRejectedError as err:
        return f"api {err.status}"
    finally:
        if "params" not in row:
            assert urlsplit(base["requests"][0]["target"]).path in visited


async def main():
    async with AsyncPublicClient() as client:
        for row in json.loads(Path("fixtures/perps_failures.json").read_text()):
            print(row["operation"], await run(client, row))


asyncio.run(main())
