"""Exercise real async actions at the mocked HTTP and signing boundaries."""
import asyncio
from calendar import timegm
import json
from pathlib import Path

import httpx
from polymarket.clients._transport import AsyncTransport
from polymarket.errors import UnexpectedResponseError
from perps_oracle import BASE, CREDENTIALS, offline_signer, session, snake


async def run(row, malformed):
    calls = []

    def fetch(request):
        assert request.method == row["method"]
        assert str(request.url) == BASE + row["path"]
        assert request.headers["POLYMARKET-PROXY"] == CREDENTIALS.proxy
        assert request.headers["POLYMARKET-SECRET"] == CREDENTIALS.secret
        calls.append(check(json.loads(request.content), row))
        return httpx.Response(200, json={} if malformed else row["response"])

    s = session()
    await s._api.close()
    async with httpx.AsyncClient(base_url=BASE, transport=httpx.MockTransport(fetch)) as client:
        s._api = AsyncTransport(base_url=BASE, client=client, header_resolver=s._resolve_auth_headers)
        try:
            op = row["operation"]
            # Python exposes the same DELETE through the dedicated action.
            name = "cancel_all_orders" if op == "executeDeleteCommand" else snake(op)
            with offline_signer() as check:
                result = await getattr(s, name)(**{snake(k): v for k, v in row["params"].items()})
            value = "ok"
            if op.startswith("create"):
                t = result.timestamp
                id_ = result.twap_id if op == "createTwap" else result.chase_id
                value = f"{id_} {timegm(t.utctimetuple()) * 1000 + t.microsecond // 1000}"
            assert value == row["expected"]
            return calls[0], value
        finally:
            await s.close()
            assert len(calls) == 1, (row["operation"], calls)


async def main():
    for row in json.loads(Path("fixtures/session_rest.json").read_text()):
        result = await run(row, False)
        try:
            await run(row, True)
        except UnexpectedResponseError:
            pass
        else:
            raise AssertionError(f"{row['operation']} accepted a malformed response")
        print(row["operation"], *result)


asyncio.run(main())
