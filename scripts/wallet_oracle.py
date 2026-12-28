"""Exercise wallet actions and ordering through the real Python secure client."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

import httpx
from polymarket._internal.actions.relayer.calls import TransactionCall
from polymarket.clients.async_secure import AsyncSecureClient
from polymarket.errors import UserInputError, UnexpectedResponseError
from polymarket.models.clob.api_key import ApiKeyCreds
from perps_oracle import snake

ADDRESS = "0x" + "0" * 39 + "1"
CREDS = ApiKeyCreds(apiKey="fixture", secret="dGVzdC1zZWNyZXQ=", passphrase="mock")
HASH = "0x" + "aa" * 32


async def run(row):
    traces, http, rpc = [], row.get("http", []).copy(), row.get("rpc", []).copy()

    async def wait():
        traces.append("wait")
        return SimpleNamespace(transaction_hash=HASH)

    async def capture(*, chain_id, call, **kwargs):
        assert chain_id == 137
        traces.append(f"send/{call.to.lower()}/{call.data.lower()}/{call.value}")
        return SimpleNamespace(transaction_id=None, transaction_hash=HASH, wait=wait)

    def send(request):
        if str(request.url) == "https://clob.polymarket.com/auth/api-keys":
            return httpx.Response(200, json={"apiKeys": [CREDS.key]})
        if str(request.url).rstrip("/") == "https://polygon.drpc.org":
            body = json.loads(request.content)

            def answer(msg):
                expected = rpc.pop(0).copy()
                result = expected.pop("result")
                assert msg["method"] == "eth_call" and msg["params"][1] == "latest"
                call = msg["params"][0]
                assert dict(call, to=call["to"].lower()) == expected
                return {"jsonrpc": "2.0", "id": msg["id"], "result": result}

            result = [answer(m) for m in body][::-1] if isinstance(body, list) else answer(body)
            return httpx.Response(200, json=result)
        step = http.pop(0)
        actual = urlsplit(str(request.url))
        expected = urlsplit(step["url"])
        assert request.method == "GET" and actual._replace(query="") == expected._replace(query="")
        assert sorted(parse_qsl(actual.query, keep_blank_values=True)) == sorted(parse_qsl(expected.query, keep_blank_values=True))
        return httpx.Response(200, json=json.loads(step["body"]))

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
                if op == "fetchTradingApprovalsState":
                    v = await s.get_trading_approvals_state(wallet=p.get("user"))
                    traces.append("complete" if v.is_fully_approved else "missing")
                    traces.extend(f"erc20/{a.token_address}/{a.spender}/{a.amount}".lower() for a in v.missing.erc20)
                    traces.extend(f"erc1155/{a.token_address}/{a.operator}".lower() for a in v.missing.erc1155)
                elif op == "setupTradingApprovals":
                    await s.setup_trading_approvals()
                    traces.append("done")
                else:
                    tx = await getattr(s, method)(**p)
                    assert tx.transaction_id is None and tx.transaction_hash == HASH
                assert not row.get("failure") or "py" in row.get("acceptedBy", ())
            except UnexpectedResponseError:
                assert row["failure"] == "schema"
                traces.append("schema")
            except UserInputError:
                assert row["failure"] == "input"
                traces.append("input")
    assert not http and not rpc
    return " ".join(traces)


async def main(suite):
    for row in json.loads(Path(f"fixtures/{suite}.json").read_text()):
        print(row["operation"], await run(row))


def replay(suite):
    asyncio.run(main(suite))
