"""Exercise real async actions at the mocked HTTP and signing boundaries."""
import asyncio
from calendar import timegm
import json
from pathlib import Path

import httpx
from polymarket.clients._transport import AsyncTransport
from polymarket.errors import AutoCancelDailyLimitError, RequestRejectedError, UnexpectedResponseError, UserInputError
from perps_oracle import BASE, CREDENTIALS, offline_signer, session, snake


async def run(row, fault=None):
    calls = []

    def fetch(request):
        assert request.method == row["method"]
        assert str(request.url) == BASE + row["path"]
        assert request.headers["POLYMARKET-PROXY"] == CREDENTIALS.proxy
        assert request.headers["POLYMARKET-SECRET"] == CREDENTIALS.secret
        calls.append(check(json.loads(request.content), row))
        if fault == "schema":
            return httpx.Response(200, json={})
        if fault == "api 422":
            return httpx.Response(422, json={"error": "refused"})
        if fault == "daily limit":
            return httpx.Response(400, json={"error": "auto_cancel_daily_limit_reached"})
        if fault == "rejected":
            return httpx.Response(200, json={"status": "err", "error": "schedule_unavailable"})
        return httpx.Response(200, json=row["response"])

    s = session()
    await s._api.close()
    async with httpx.AsyncClient(base_url=BASE, transport=httpx.MockTransport(fetch)) as client:
        s._api = AsyncTransport(base_url=BASE, client=client, header_resolver=s._resolve_auth_headers)
        try:
            op = row["operation"]
            # Python exposes the same DELETE through the dedicated action.
            name = "cancel_all_orders" if op == "executeDeleteCommand" else snake(op)
            params = {snake(k): v for k, v in row["params"].items()}
            if op == "executeDeleteCommand":
                args = params["op"][1]
                params = {"instrument_id": args[0] if args else None, "expires_at": params.get("expires_at")}
            with offline_signer() as check:
                result = await getattr(s, name)(**params)
            value = "ok"
            if op.startswith("create"):
                t = result.timestamp
                id_ = result.twap_id if op == "createTwap" else result.chase_id
                value = f"{id_} {timegm(t.utctimetuple()) * 1000 + t.microsecond // 1000}"
            return calls[0], value
        except UserInputError:
            assert not calls
            return "-", "invalid"
        except UnexpectedResponseError:
            return calls[0], "schema"
        except AutoCancelDailyLimitError:
            return calls[0], "daily limit"
        except RequestRejectedError as exc:
            return calls[0], "rejected" if exc.status == 200 else "api " + str(exc.status)
        finally:
            await s.close()
            assert len(calls) == (0 if row["expected"] == "invalid" else 1), row["operation"]


async def main():
    for row in json.loads(Path("fixtures/session_rest.json").read_text()):
        digest, result = await run(row)
        values = [result]
        for failure in row["failures"]:
            again, outcome = await run(row, failure)
            assert digest == again
            values.append(outcome)
        print(row["operation"], digest, " | ".join(values))


asyncio.run(main())
