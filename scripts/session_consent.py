"""Exercise owner consent without private keys or network I/O."""
import asyncio
import json
from pathlib import Path

import httpx
from polymarket._internal.perps_session import PerpsSession
from polymarket.clients._transport import AsyncTransport
from polymarket.errors import RequestRejectedError, UnexpectedResponseError, UserInputError
from polymarket.models.perps.builders import PerpsBuilderAttribution
from perps_oracle import BASE, CREDENTIALS, offline_signer


async def run(row):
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
            return httpx.Response(422 if row.get("failure") == "api 422" else 200, json=row["response"])
        assert n == 3 and str(request.url) == BASE + "/v1/info/builder?address=" + row["builder"]
        return httpx.Response(200, json=row["status"])

    terms = PerpsBuilderAttribution(address=row["configured"], fee_rate="0.001") if row["configured"] else None
    s = PerpsSession(chain_id=137, credentials=CREDENTIALS, rest_url=BASE, ws_url="wss://fixture.invalid",
                     owner_signer=row["owner"], builder_attribution=terms)
    await s._api.close()
    with offline_signer(row["owner"]) as check:
        async with httpx.AsyncClient(base_url=BASE, transport=httpx.MockTransport(fetch)) as client:
            s._api = AsyncTransport(base_url=BASE, client=client, header_resolver=s._resolve_auth_headers)
            try:
                builder = row["params"].get("builderAddress")
                if row["operation"] == "approveBuilderFee":
                    v = await s.approve_builder_fee(max_fee_rate=row["params"]["maxFeeRate"], builder_address=builder)
                else:
                    v = await s.revoke_builder_fee(builder)
                b = s.builder_attribution
                return (hashes[0], v.trader, v.builder, format(v.max_fee_rate, "f"), v.approval_version,
                        round(v.timestamp.timestamp() * 1000), v.sequence,
                        b.address if b else "-", format(b.fee_rate, "f") if b else "-")
            except UserInputError:
                return "-", "invalid"
            except UnexpectedResponseError:
                return hashes[0], "schema"
            except RequestRejectedError as exc:
                return hashes[0], "api", exc.status
            finally:
                await s.close()
                count = int("previous" in row) if row.get("failure") == "invalid" else (3 if "failure" not in row and "status" in row else 2)
                assert len(requests) == count, row["scenario"]


async def main():
    for row in json.loads(Path("fixtures/session_consent.json").read_text()):
        print(row["operation"], *await run(row))


asyncio.run(main())
