"""Exercise session-key and relay workflows using only intercepted HTTP."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from eth_account.messages import encode_typed_data
from eth_utils import keccak
import httpx
from polymarket.auth import RelayerApiKey
from polymarket.clients.async_secure import AsyncSecureClient
from polymarket.errors import RequestRejectedError, TransactionFailedError, UnexpectedResponseError, UserInputError
from polymarket.models.clob.api_key import ApiKeyCreds
from perps_oracle import snake

ADDRESS = "0x" + "0" * 39 + "1"
SIG = bytes.fromhex("ab" * 64 + "1b")
CREDS = ApiKeyCreds(apiKey="fixture", secret="dGVzdC1zZWNyZXQ=", passphrase="mock")
KEY = RelayerApiKey(address=ADDRESS, key="relay-key")
CLOB = "https://clob.polymarket.com"
RELAY = "https://relayer-v2.polymarket.com"


def digest(payload):
    msg = encode_typed_data(full_message=payload)
    return "0x" + keccak(b"\x19" + msg.version + msg.header + msg.body).hex()


def project_key(k):
    return f"{k.address.lower()}/{int(k.valid_until.timestamp())}/{','.join(k.scopes)}"


async def plan(s, op, args):
    p = await s.plan_directional_split(**args) if "max_spend" in args else await s.plan_collateral_return(**args)
    if op.startswith("execute"):
        h = await getattr(s, snake(op))(plan=p)
        return f"{h.transaction_id} {h.transaction_hash}"
    ops = []
    for o in p.operations:
        id_ = o.condition_id or o.event_id or getattr(o, "position_id", None) or "-"
        merge = getattr(o, "source_merge", None)
        remaining = format(merge.outstanding_amount.normalize(), "f") if merge else "-"
        ops.append(f"{o.kind}/{o.amount.normalize():f}/{id_}/{remaining}")
    return " ".join(map(str, (p.plan_hash, p.block_number, getattr(p, "scope", "combo"),
                              p.net_pusd_out, p.final_pusd, p.required_pusd_input,
                              p.operation_count, len(getattr(p, "router_calls", (None,))), *ops)))


async def dispatch(s, row):
    p = {snake(k): v for k, v in row["params"].items()}
    op = row["operation"]
    if op == "setup_gasless_wallet":
        assert await s.setup_gasless_wallet() is s
        return s.wallet.lower()
    if op == "is_gasless_ready":
        assert await s.is_gasless_ready() is True
        return s.wallet.lower()
    if op == "transferErc20":
        p["amount"] = int(p["amount"])
        h = await s.transfer_erc20(**p)
        done = await h.wait()
        return f"{h.transaction_id} {done.transaction_hash}"
    if op in ("planCollateralReturn", "planDirectionalSplit", "executePlan", "executeCollateralReturnPlan"):
        return await plan(s, op, p)
    if op == "fetchSessionKeys":
        return " ".join(map(project_key, await s.fetch_session_keys())) or "none"
    if op == "authorizeSessionKey":
        result = await s.authorize_session_key(**p)
        return f"{project_key(result.session_key)} {result.transaction.transaction_id} {result.transaction.transaction_hash}"
    if op == "revokeSessionKey":
        await s.revoke_session_key(**p)
        return "revoked"
    raise AssertionError(op)


def addresses(data):
    if isinstance(data, dict):
        return {k: addresses(v) for k, v in data.items()}
    if isinstance(data, list):
        return list(map(addresses, data))
    if isinstance(data, str) and data.startswith("0x") and len(data) == 42:
        return data.lower()
    return data


async def run(row):
    # The pinned Python response model requires fenced before registry polling.
    if "pythonFailure" in row:
        row = dict(row, failure=row["pythonFailure"], steps=row["steps"][:-1])
    steps, signatures = row["steps"].copy(), []

    def expected():
        value = row["batches"][len(signatures)] if "batches" in row else row["typed"]
        return digest(json.loads(value))

    def sign(*, full_message):
        signed = digest(full_message)
        assert signed == expected()
        signatures.append(signed)
        return SimpleNamespace(signature=SIG)

    def sign_message(msg):
        if msg.version == b"E":
            assert msg.header == b"thereum Signed Message:\n32" and len(msg.body) == 32
            signed = "0x" + msg.body.hex()
        else:
            signed = "0x" + keccak(b"\x19" + msg.version + msg.header + msg.body).hex()
            assert signed == expected()
        signatures.append(signed)
        return SimpleNamespace(signature=SIG)

    def send(request):
        url = str(request.url)
        h = request.headers
        if url.rstrip("/") == "https://polygon.drpc.org":
            step = steps.pop(0)
            assert url.rstrip("/") == step["url"].rstrip("/")
            assert "RELAYER_API_KEY" not in h and "POLY_API_KEY" not in h
            call = json.loads(request.content)
            assert addresses(dict(call, id=1)) == addresses(json.loads(step["wire"])), call
            return httpx.Response(200, json=dict(step["response"], id=call["id"]))
        if url.startswith(CLOB + "/"):
            assert h["POLY_API_KEY"] == CREDS.key and h["POLY_SIGNATURE"]
            assert "RELAYER_API_KEY" not in h
            if not row.get("deployment") and url == CLOB + "/auth/api-keys":
                return httpx.Response(200, json={"apiKeys": [CREDS.key]})
        elif row.get("defaultWallet") and len(steps) == len(row["steps"]):
            # Python uses a public client for the first legacy-wallet lookup.
            assert "RELAYER_API_KEY" not in h and "POLY_API_KEY" not in h
        else:
            assert h["RELAYER_API_KEY"] == "relay-key" and h["RELAYER_API_KEY_ADDRESS"] == ADDRESS
            assert "POLY_API_KEY" not in h
        if url.startswith(RELAY + "/deployed?") and not row.get("deployment"):
            assert request.url.params["address"].lower() == row["wallet"]
            return httpx.Response(200, json={"deployed": True})
        step = steps.pop(0)
        assert url.lower() == step.get("pythonUrl", step["url"]).lower(), url
        assert request.method == ("POST" if "wire" in step else "GET")
        assert h.get("Idempotency-Key") == step.get("idempotency")
        if "wire" in step:
            assert addresses(json.loads(request.content)) == addresses(json.loads(step["wire"])), request.content
        return httpx.Response(step.get("status", 200), json=step["response"])

    init = httpx.AsyncClient.__init__

    def offline(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(send)
        init(self, *args, **kwargs)

    signer = SimpleNamespace(address=ADDRESS, sign_typed_data=sign, sign_message=sign_message)
    with patch("time.time", return_value=1700000000), patch.object(httpx.AsyncClient, "__init__", offline), \
            patch("polymarket.clients.async_secure.Account.from_key", return_value=signer):
        try:
            s = await AsyncSecureClient.create(private_key="unused", wallet=None if row.get("defaultWallet") else row["wallet"],
                                               credentials=CREDS, api_key=KEY)
            async with s:
                result = await dispatch(s, row)
                assert not row.get("failure")
        except (TransactionFailedError, UnexpectedResponseError, UserInputError, RequestRejectedError) as e:
            result = {TransactionFailedError: "failed", UnexpectedResponseError: "schema",
                      RequestRejectedError: "rejected", UserInputError: "input"}[type(e)]
            assert result == row["failure"]
        assert not steps
        assert len(signatures) <= len(row.get("batches", [None]))
        return ",".join(signatures) or "-", result


async def main(suite):
    for row in json.loads(Path(f"fixtures/{suite}.json").read_text()):
        print(row["operation"], *(await run(row)))


def replay(suite):
    asyncio.run(main(suite))
