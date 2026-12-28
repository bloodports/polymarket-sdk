"""Check owner signatures, commands and proxy creation with synthetic identities."""
import asyncio
from calendar import timegm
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
        options = dict(builder_attribution=params.get("builderAttribution"),
                       include_builder_fills=params.get("includeBuilderFills", False))
        if "credentials" in params:
            p = params["credentials"]
            saved = PerpsCredentials(
                proxy=p["proxy"], private_key="0x" + ("01" if p["privateKey"] == "fixture" else "02") * 32,
                secret=p["secret"], expires_at=Clock.fromtimestamp(p["expiresAt"] / 1000, tz=timezone.utc),
            )
            s = await client.open_perps_session(credentials=saved, **options)
        else:
            ttl = timedelta(milliseconds=params["expiresIn"])
            s = await client.open_perps_session(expires_in=ttl, label=params.get("label"), **options)
        try:
            if options["include_builder_fills"]:
                await asyncio.sleep(0)  # let the optional channel run
            assert not s.closed
            keys = s.credentials
            assert keys.private_key == "0x" + "01" * 32
            assert keys.secret == SECRET
            stamp = timegm(keys.expires_at.utctimetuple()) * 1000 + keys.expires_at.microsecond // 1000
            terms = s.builder_attribution
            builder = f"{terms.address.lower()} {terms.fee_rate:f}" if terms else "- -"
        finally:
            await s.close()
        assert s.closed
        return f"{keys.proxy.lower()} {stamp} key-ok secret-ok false {builder} true"
    if op == "withdrawFromPerps":
        return await client.withdraw_from_perps(amount=int(params["amount"]))
    if op == "revokePerpsCredentials":
        await client.revoke_perps_credentials(proxy=params["proxy"])
        return "revoked"
    raise AssertionError(op)


async def run(row):
    steps, signatures = row["steps"].copy(), []
    calls, closes = [], []
    if "pyReadApprovals" in row:
        # Python reads both endpoints before testing the disabled flag.
        steps.append(row["pyReadApprovals"])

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
                assert idx == 2 or idx == 3 and row["params"].get("includeBuilderFills")
                channels = ["balances","portfolio","orders","fills","funding","deposits","withdrawals","notifications","tpsl"]
                assert frame == {"id": idx, "req": "sub", "chs": channels if idx == 2 else ["builderFills"]}
                self.consume({"id": idx, "data": [{"status": "ok"}]})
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
        if row["params"].get("credentials", {}).get("secret") == "":
            assert str(request.url) == ROOT + "/v1/account/credentials"
            assert request.headers["POLYMARKET-SECRET"] == ""
            return httpx.Response(422, json={"error": "empty secret"})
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
                assert result == row.get("pyFailure", row["failure"])
        opened = row["operation"] == "openPerpsSession" and not row.get("failure")
        assert not steps
        assert len(calls) == (2 + int(row["params"].get("includeBuilderFills", False)) if opened else 0)
        # On a disabled builder Python also disposes the unconnected wrapper.
        assert len(closes) == int(opened or "pyReadApprovals" in row)
        assert len(signatures) == int(any(x["method"] != "GET" for x in row["steps"]))
        return signatures[0] if signatures else "-", result


async def main():
    for row in json.loads(Path("fixtures/owner_keys.json").read_text()):
        print(row["operation"], *(await run(row)))


asyncio.run(main())
