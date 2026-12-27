"""Exercise owner consent without private keys or network I/O."""
import asyncio
import json
from pathlib import Path

import httpx
from polymarket._internal.perps_session import PerpsSession
from polymarket.clients._transport import AsyncTransport
from polymarket.errors import UnexpectedResponseError
from polymarket.models.perps.builders import PerpsBuilderAttribution
from perps_oracle import BASE, CREDENTIALS, offline_signer


async def run(row, malformed):
    requests, hashes = [], []
    path = BASE + "/v1/account/builder-approvals"

    def fetch(request):
        requests.append(request)
        n = len(requests)
        assert request.method == ("POST" if n == 2 else "GET")
        if n == 1:
            assert str(request.url) == path + "?builder=" + row["builder"]
            return httpx.Response(200, json=row["previous"])
        if n == 2:
            assert str(request.url) == path
            hashes.append(check(json.loads(request.content), row))
            return httpx.Response(200, json={} if malformed else row["response"])
        assert n == 3 and str(request.url) == BASE + "/v1/info/builder?address=" + row["builder"]
        return httpx.Response(200, json=row["status"])

    terms = PerpsBuilderAttribution(address=row["builder"], fee_rate="0.001")
    s = PerpsSession(chain_id=137, credentials=CREDENTIALS, rest_url=BASE, ws_url="wss://fixture.invalid",
                     owner_signer=row["owner"], builder_attribution=terms)
    await s._api.close()
    with offline_signer(row["owner"]) as check:
        async with httpx.AsyncClient(base_url=BASE, transport=httpx.MockTransport(fetch)) as client:
            s._api = AsyncTransport(base_url=BASE, client=client, header_resolver=s._resolve_auth_headers)
            try:
                if row["operation"] == "approveBuilderFee":
                    v = await s.approve_builder_fee(max_fee_rate=row["params"]["maxFeeRate"])
                else:
                    v = await s.revoke_builder_fee()
                b = s.builder_attribution
                text = f"{v.approval_version} {v.max_fee_rate} {b.fee_rate if b else 'none'}"
                assert text == row["expected"], text
                return hashes[0], text
            finally:
                await s.close()
                assert len(requests) == (3 if not malformed and "status" in row else 2)


async def main():
    for row in json.loads(Path("fixtures/session_consent.json").read_text()):
        result = await run(row, False)
        try:
            await run(row, True)
        except UnexpectedResponseError:
            pass
        else:
            raise AssertionError("accepted malformed consent")
        print(row["operation"], *result)


asyncio.run(main())
