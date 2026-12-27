"""Drive the Python RFQ quoter through its public event helpers with a scripted socket."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from polymarket.clients.async_secure import AsyncSecureClient
from polymarket.errors import TransportError, UserInputError
from polymarket.models.clob.api_key import ApiKeyCreds
from polymarket.rfq import (
    RfqCancelQuoteRejectedError, RfqConfirmationRejectedError, RfqQuoteReference,
    RfqQuoteRejectedError,
)

ADDRESS = "0x" + "0" * 39 + "1"
SIG = bytes.fromhex("ab" * 64 + "1b")
CREDS = ApiKeyCreds(apiKey="fixture", secret="dGVzdC1zZWNyZXQ=", passphrase="mock")


async def dispatch(client, op, params):
    s = await client.open_rfq_session()
    async with s:
        if op == "openRfqSession":
            return "ready"
        if op == "connect":
            assert await client.open_rfq_session() is s
            return "ready"
        if op == "close":
            await s.close()
            await s.close()
            assert s.closed
            return "closed"
        if op == "quote":
            q = await anext(s)
            assert q.type == "quote_request"
            ref = await q.quote(**params)
            t = await anext(s)
            assert t.type == "trade"
            return f"{ref.rfq_id} {ref.quote_id} {t.rfq_id} {t.executed_at}"
        if op == "cancelQuote":
            a = await s.cancel_quote(RfqQuoteReference(rfq_id="r", quote_id="q"))
            return f"{a.rfq_id} {a.quote_id}"
        if op == "respondToConfirmation":
            e = await anext(s)
            assert e.type == "confirmation_request"
            a = await (e.confirm() if params["decision"] == "CONFIRM" else e.decline())
            return f"{a.rfq_id} {a.quote_id}"
        raise AssertionError(op)


async def run(row):
    steps, signatures = row["steps"].copy(), []
    opens, closes = [], []

    class Connection:
        def __init__(self, *, logger):
            self.consume = None

        async def connect(self, *, url, on_message, **kwargs):
            assert url == "wss://combos-rfq-gateway-quoter.polymarket.com/ws/rfq"
            opens.append(1)
            self.consume = on_message

        async def send(self, frame):
            step = steps.pop(0)
            assert json.loads(step["send"]) == frame
            for reply in step["receive"]:
                self.consume(reply)
            return True

        async def close(self):
            closes.append(1)

    def sign(*, full_message):
        assert full_message["domain"]["chainId"] == 137
        assert full_message["primaryType"] == "Order"
        assert int(full_message["message"]["timestamp"]) == 1700000000
        assert int(full_message["message"]["salt"]) == 42
        signatures.append(SIG)
        return SimpleNamespace(signature=SIG)

    def send(request):
        assert str(request.url) == "https://clob.polymarket.com/auth/api-keys"
        return httpx.Response(200, json={"apiKeys": [CREDS.key]})

    init = httpx.AsyncClient.__init__

    def offline(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(send)
        init(self, *args, **kwargs)

    signer = SimpleNamespace(address=ADDRESS, sign_typed_data=sign)
    with patch("time.time", return_value=1700000000), patch.object(httpx.AsyncClient, "__init__", offline), \
            patch("polymarket.clients.async_secure.Account.from_key", return_value=signer), \
            patch("polymarket._internal.rfq.secrets.randbits", return_value=42), \
            patch("polymarket._internal.rfq.AsyncWebSocketConnection", Connection):
        s = await AsyncSecureClient.create(private_key="unused", wallet=ADDRESS, credentials=CREDS)
        async with s:
            try:
                result = await dispatch(s, row["operation"], row["params"])
            except (RfqCancelQuoteRejectedError, RfqQuoteRejectedError, RfqConfirmationRejectedError) as e:
                assert row["failure"] == e.code
                result = e.code
            except TransportError:
                assert row["failure"] == "auth"
                result = "auth"
            except UserInputError:
                assert row["failure"] == "invalid"
                result = "invalid"
        assert not steps
        assert opens == [1] and closes == [1]
        assert len(signatures) == int(row["operation"] == "quote" and row.get("failure") != "invalid")
        return result


async def main():
    for row in json.loads(Path("fixtures/rfq_ws.json").read_text()):
        print(row["operation"], await run(row))


asyncio.run(main())
