"""Exercise wallet actions and ordering through the real Python secure client."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from polymarket._internal.actions.relayer.calls import TransactionCall
from polymarket.clients.async_secure import AsyncSecureClient
from polymarket.errors import UserInputError
from polymarket.models.clob.api_key import ApiKeyCreds
from perps_oracle import snake

ADDRESS = "0x" + "0" * 39 + "1"
CREDS = ApiKeyCreds(apiKey="fixture", secret="dGVzdC1zZWNyZXQ=", passphrase="mock")
HASH = "0x" + "aa" * 32


async def run(row):
    traces = []

    async def wait():
        traces.append("wait")
        return SimpleNamespace(transaction_hash=HASH)

    async def capture(*, chain_id, call, **kwargs):
        assert chain_id == 137
        traces.append(f"send/{call.to.lower()}/{call.data.lower()}/{call.value}")
        return SimpleNamespace(transaction_hash=HASH, wait=wait)

    def send(request):
        assert str(request.url) == "https://clob.polymarket.com/auth/api-keys"
        return httpx.Response(200, json={"apiKeys": [CREDS.key]})

    init = httpx.AsyncClient.__init__

    def offline(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(send)
        init(self, *args, **kwargs)

    signer = SimpleNamespace(address=ADDRESS)
    with patch.object(httpx.AsyncClient, "__init__", offline), \
            patch("polymarket.clients.async_secure.Account.from_key", return_value=signer), \
            patch("polymarket.clients.async_secure.broadcast_eoa_call", capture):
        s = await AsyncSecureClient.create(private_key="unused", wallet=ADDRESS, credentials=CREDS)
        async with s:
            op = row["operation"]
            p = {snake(k): v for k, v in row["params"].items()}
            if "amount" in p and p["amount"] != "max":
                p["amount"] = int(p["amount"])
            if "calls" in p:
                p["calls"] = [TransactionCall(to=c["to"], data=c["data"], value=int(c["value"])) for c in p["calls"]]
            try:
                method = {"approveErc20": "approve_erc20", "approveErc1155ForAll": "approve_erc1155_for_all",
                          "transferErc20": "transfer_erc20"}.get(op, snake(op))
                tx = await getattr(s, method)(**p)
                assert tx.transaction_hash == HASH and not row.get("failure")
            except UserInputError:
                assert row["failure"] == "input"
                traces.append("input")
    return " ".join(traces)


async def main(suite):
    for row in json.loads(Path(f"fixtures/{suite}.json").read_text()):
        print(row["operation"], await run(row))


def replay(suite):
    asyncio.run(main(suite))
