"""Reference requests from AsyncPublicClient and AsyncSecureClient with closed HTTP."""
from types import SimpleNamespace
import re
from unittest.mock import patch
from urllib.parse import quote, urlencode

import httpx
import cursor_bridge
from polymarket.auth import RelayerApiKey
from polymarket.clients.async_public import AsyncPublicClient
from polymarket.clients.async_secure import AsyncSecureClient
from polymarket.models.clob.api_key import ApiKeyCreds
from polymarket.errors import OrderHeartbeatMismatchError, RequestRejectedError, UnexpectedResponseError, UserInputError

ADDRESS = "0x" + "0" * 39 + "1"
CREDS = ApiKeyCreds(apiKey="fixture", secret="dGVzdC1zZWNyZXQ=", passphrase="mock")


def snake(key):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", key).lower().replace("volume24hr", "volume_24hr")


async def replay(row, sample, secure, *, positional=(), project=None):
    op = row["operation"]
    args = {snake(k): v for k, v in row["params"].items()}
    name = snake(op).replace("fetch_", "get_")
    cursor = args.pop("cursor", None)
    if op == "fetchTotalEarningsForUserForDay" and cursor:
        return "unsupported"
    signed = secure and op != "get_builder_fee_rates"
    requests = []

    def send(request):
        url = request.url
        if row.get("wallet") and url.host == "relayer-v2.polymarket.com" and url.path == "/deployed":
            assert request.method == "GET" and url.params["address"].lower() == row["wallet"]
            assert "poly_api_key" not in request.headers
            return httpx.Response(200, json={"deployed": True})
        assert url.host == "clob.polymarket.com" and url.scheme == "https"
        if url.path == "/auth/api-keys" and secure:
            return httpx.Response(200, json={"apiKeys": [CREDS.key]})
        assert request.method == sample.get("method", "GET")
        assert request.headers.get("poly_api_key") == (CREDS.key if signed else None)
        sig = request.headers.get("poly_signature")
        if signed:
            assert sig and request.headers["poly_timestamp"] == "1700000000"
        query = urlencode(sorted(url.params.multi_items(), key=lambda p: p[0]), quote_via=quote)
        path = url.raw_path.split(b"?")[0].decode() + ("?" + query if query else "")
        requests.append(path + ("#" + sig if signed else ""))
        assert len(requests) <= (2 if row.get("resume") else 1)
        body = row.get("body", sample["response"])
        if row.get("resume"):
            end = "" if op == "listWalletOpenOrders" else "LTE="
            body = {**body, "next_cursor": row.get("marker", "new+") if len(requests) == 1 else end}
        if body is None:
            return httpx.Response(200, content=b"null", headers={"content-type": "application/json"})
        return httpx.Response(row.get("status", 200), json=body)

    init = httpx.AsyncClient.__init__

    def offline(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(send)
        init(self, *args, **kwargs)

    signer = SimpleNamespace(address=ADDRESS)
    with patch("time.time", return_value=1700000000), patch.object(httpx.AsyncClient, "__init__", offline), \
            patch("polymarket.clients.async_secure.Account.from_key", return_value=signer):
        key = RelayerApiKey(address=ADDRESS, key="relay-key") if row.get("wallet") else None
        client = (await AsyncSecureClient.create(private_key="unused", wallet=row.get("wallet", ADDRESS),
                                                 credentials=CREDS, api_key=key)
                  if secure else AsyncPublicClient())
        async with client:
            try:
                action = getattr(client, name)(*positional, **args)
                if cursor:
                    action = action.from_cursor(cursor)
                first = await (action.first_page() if op.startswith("list") else action)
                data = row.get("body", sample["response"])
                if op.startswith("cancel"):
                    assert list(first.canceled) == data["canceled"]
                    assert first.not_canceled == data.get("not_canceled", {})
                if op == "sendOrderHeartbeat":
                    assert first.heartbeat_id == data["heartbeat_id"]
                if "size" in row:
                    assert len(first) == row["size"]
                if row.get("resume"):
                    assert first.next_cursor == row.get("marker", "new+")
                    last = await action.from_cursor(cursor_bridge.checkpoint(op, first.next_cursor)).first_page()
                    assert not last.has_more
                assert len(requests) == (2 if row.get("resume") else 1)
                return " ".join(requests) + (" " + project(first) if project else "")
            except UserInputError:
                if op == "get_builder_fee_rates" and row.get("status") == 404:
                    assert len(requests) == 1
                    return requests[0] + " unknown"
                assert not requests
                return "invalid"
            except UnexpectedResponseError:
                return "schema"
            except OrderHeartbeatMismatchError as err:
                return f'mismatch "{err.heartbeat_id}"'
            except RequestRejectedError as err:
                if err.restriction:
                    delay = "-" if err.retry_after is None else f"{err.retry_after:g}"
                    return f"{err.restriction} {delay}"
                return f"api {err.status}"
