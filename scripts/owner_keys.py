"""Check owner signatures, commands and proxy creation with synthetic identities."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from eth_account.messages import encode_typed_data
from eth_utils import keccak
import httpx
from polymarket.clients.async_secure import AsyncSecureClient
from polymarket.errors import RequestRejectedError, UnexpectedResponseError, UserInputError
from polymarket.models.clob.api_key import ApiKeyCreds
from polymarket.models.perps.credentials import PerpsCredentials

ADDRESS = "0x" + "0" * 39 + "1"
SIG = bytes.fromhex("ab" * 64 + "1b")
CREDS = ApiKeyCreds(apiKey="fixture", secret="dGVzdC1zZWNyZXQ=", passphrase="mock")
PROXY = "0x1a642f0e3c3af545e7acbd38b07251b3990914f1"
SECRET = "stub only"
ROOT = "https://api.perpetuals.polymarket.com"


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls.fromtimestamp(1700000000, tz=tz)


def digest(payload):
    msg = encode_typed_data(full_message=payload)
    return "0x" + keccak(b"\x19" + msg.version + msg.header + msg.body).hex()


async def dispatch(client, op, params):
    if op == "openPerpsSession":
        if params.get("resume"):
            saved = PerpsCredentials(
                proxy=PROXY, private_key="0x" + "01" * 32, secret=SECRET,
                expires_at=Clock.fromtimestamp(4102444700, tz=timezone.utc),
            )
            s = await client.open_perps_session(credentials=saved)
        else:
            ttl = timedelta(milliseconds=params["expiresIn"])
            s = await client.open_perps_session(expires_in=ttl, label=params.get("label"))
        try:
            return f"{s.credentials.proxy.lower()} {int(s.credentials.expires_at.timestamp()) * 1000}"
        finally:
            await s.close()
    if op == "withdrawFromPerps":
        return await client.withdraw_from_perps(amount=int(params["amount"]))
    if op == "revokePerpsCredentials":
        await client.revoke_perps_credentials(proxy=params["proxy"])
        return "revoked"
    raise AssertionError(op)


async def run(row):
    steps, signatures = row["steps"].copy(), []
    calls, closes = [], []

    class Connection:
        def __init__(self, **kwargs):
            self.consume = None

        async def connect(self, *, url, on_message, **kwargs):
            assert url == "wss://ws.perpetuals.polymarket.com/v1/ws"
            self.consume = on_message

        async def send(self, frame):
            calls.append(frame)
            idx = len(calls)
            if idx == 1:
                assert frame["op"]["type"] == "auth"
                assert frame["op"]["args"]["proxy"].lower() == PROXY
                assert frame["op"]["args"]["secret"] == SECRET
                self.consume({"id": 1, "data": {"status": "ok"}})
            else:
                assert idx == 2 and frame["req"] == "sub"
                self.consume({"id": 2, "data": [{"status": "ok"}]})
            return True

        async def close(self):
            closes.append(1)

    def sign(*, full_message):
        signed = digest(full_message)
        assert signed == digest(json.loads(row["typed"]))
        signatures.append(signed)
        return SimpleNamespace(signature=SIG)

    def send(request):
        if str(request.url) == "https://clob.polymarket.com/auth/api-keys":
            return httpx.Response(200, json={"apiKeys": [CREDS.key]})
        step = steps.pop(0)
        assert request.method == step["method"]
        assert str(request.url) == ROOT + step["path"]
        if request.method == "GET":
            assert request.headers["POLYMARKET-PROXY"].lower() == PROXY
            assert request.headers["POLYMARKET-SECRET"] == SECRET
        else:
            assert "POLYMARKET-PROXY" not in request.headers
            assert "POLYMARKET-SECRET" not in request.headers
            body = json.loads(request.content)
            if body["op"]["type"] == "createProxy":
                body["op"]["args"]["proxy"] = body["op"]["args"]["proxy"].lower()
            assert body == json.loads(step["wire"]), body
        return httpx.Response(200, json=step["response"])

    init = httpx.AsyncClient.__init__

    def offline(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(send)
        init(self, *args, **kwargs)

    signer = SimpleNamespace(address=ADDRESS, sign_typed_data=sign)
    with patch("time.time", return_value=1700000000), patch.object(httpx.AsyncClient, "__init__", offline), \
            patch("polymarket._internal.actions.perps.credentials.datetime", Clock), \
            patch("polymarket._internal.actions.perps.credentials.secrets.token_bytes", side_effect=lambda n: bytes([1]) * n), \
            patch("polymarket._internal.actions.perps.signing.secrets.randbits", return_value=42), \
            patch("polymarket._internal.perps_session.AsyncWebSocketConnection", Connection):
        with patch("polymarket.clients.async_secure.Account.from_key", return_value=signer):
            s = await AsyncSecureClient.create(private_key="unused", wallet=ADDRESS, credentials=CREDS)
        async with s:
            try:
                result = await dispatch(s, row["operation"], row["params"])
                assert not row.get("failure")
            except (RequestRejectedError, UnexpectedResponseError, UserInputError) as e:
                result = {RequestRejectedError: "rejected", UnexpectedResponseError: "schema", UserInputError: "input"}[type(e)]
                assert result == row["failure"]
        opened = row["operation"] == "openPerpsSession" and not row.get("failure")
        assert not steps
        assert len(calls) == (2 if opened else 0)
        assert len(closes) == int(opened)
        assert len(signatures) == int(any(x["method"] != "GET" for x in row["steps"]))
        return signatures[0] if signatures else "-", result


async def main():
    for row in json.loads(Path("fixtures/owner_keys.json").read_text()):
        print(row["operation"], *(await run(row)))


asyncio.run(main())
