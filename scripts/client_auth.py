"""Exercise the async client's lifecycle using synthetic keys and in-process HTTP."""
import asyncio
from base64 import urlsafe_b64encode
from calendar import timegm
import hmac
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from polymarket.auth import BuilderApiKey
from polymarket.clients.async_public import AsyncPublicClient
from polymarket.clients.async_secure import AsyncSecureClient
from polymarket.errors import RequestRejectedError
from polymarket.models.clob.api_key import ApiKeyCreds

ADDRESS = "0x" + "0" * 39 + "1"
SIG = bytes.fromhex("ab" * 64 + "1b")
CREDS = ApiKeyCreds(apiKey="fixture", secret="dGVzdC1zZWNyZXQ=", passphrase="mock")


def mac(method, path):
    raw = ("1700000000" + method + path).encode()
    return urlsafe_b64encode(hmac.digest(b"test-secret", raw, "sha256")).decode()


async def replay(row):
    op, mode = row["operation"], row["mode"]
    requests, signatures = row["requests"].copy(), []
    nonce = 9 if mode == "fresh" else 0

    def sign(*, full_message):
        assert not signatures
        assert full_message["domain"]["chainId"] == 137
        assert full_message["domain"]["name"] == "ClobAuthDomain"
        assert full_message["primaryType"] == "ClobAuth"
        assert full_message["message"]["address"] == ADDRESS
        assert full_message["message"]["timestamp"] == "1700000000"
        assert full_message["message"]["nonce"] == nonce
        signatures.append(SIG)
        return SimpleNamespace(signature=SIG)

    async def send(client, request, **kwargs):
        item = requests.pop(0)
        method, path = item["method"], item["path"]
        assert str(request.url) == "https://clob.polymarket.com" + path
        assert request.method == method
        if "hmac" in item:
            assert item["hmac"] == mac(method, path)
        h = request.headers
        if "POLY_NONCE" in h:
            assert h["POLY_NONCE"] == str(nonce)
            assert h["POLY_SIGNATURE"] == "0x" + SIG.hex()
        elif method == "DELETE" and path.endswith("builder-api-key"):
            assert h["POLY_BUILDER_API_KEY"] == "builder"
            assert h["POLY_BUILDER_SIGNATURE"] == mac(method, path)
        else:
            assert h["POLY_API_KEY"] == CREDS.key and h["POLY_PASSPHRASE"] == CREDS.passphrase
            assert h["POLY_SIGNATURE"] == mac(method, path)
        if "POLY_BUILDER_API_KEY" not in h:
            assert h["POLY_TIMESTAMP"] == "1700000000"
            assert h["POLY_ADDRESS"] == ADDRESS
        return httpx.Response(item["status"], json=item["body"], request=request)

    signer = SimpleNamespace(address=ADDRESS, sign_typed_data=sign)
    key = None
    if op == "revoke_builder_api_key":
        key = BuilderApiKey(key="builder", secret=CREDS.secret, passphrase="mock")
    with patch("time.time", return_value=1700000000), patch.object(httpx.AsyncClient, "send", send), \
            patch("polymarket.clients.async_secure.Account.from_key", return_value=signer):
        s = None
        try:
            s = await AsyncSecureClient.create(private_key="unused", wallet=ADDRESS, nonce=nonce,
                                               credentials=None if mode == "fresh" else CREDS, api_key=key)
            assert s.credentials.key == CREDS.key
            if op == "beginAuthentication":
                return "activated" if signatures else "reused"
            if op == "endAuthentication":
                pub = await s.end_authentication()
                assert isinstance(pub, AsyncPublicClient)
                await pub.close()
                return "public"
            if op == "closeSubscriptions":
                await s.close()
                return "closed"
            if op in ("isPublicClient", "isSecureClient"):
                async with AsyncPublicClient() as pub:
                    cls = AsyncPublicClient if op == "isPublicClient" else AsyncSecureClient
                    return f"{isinstance(pub, cls)} {isinstance(s, cls)}".lower()
            if op == "credentials":
                return s.credentials.key
            if op == "environment":
                return s.environment.name
            if op in ("signer", "wallet", "wallet_type"):
                return getattr(s, op)
            v = await getattr(s, op)()
            if op == "fetch_api_keys":
                return v[0]
            if op == "create_builder_api_key":
                return v.key
            if op == "fetch_builder_api_keys":
                t = v[1].created_at
                return f"{v[0].key} {v[1].key} {timegm(t.utctimetuple()) * 1000 + t.microsecond // 1000}"
            return "ok"
        except RequestRejectedError as exc:
            if op == "beginAuthentication" and exc.status == 403:
                return "denied"
            raise
        finally:
            if s:
                await s.close()
            assert not requests, op


async def main():
    for row in json.loads(Path("fixtures/client_auth.json").read_text()):
        result = await replay(row)
        assert result == row["expected"], (row["operation"], result)
        print(row["operation"], result)


asyncio.run(main())
