"""Run request and acceptance actions with separate synthetic builder and L2 keys."""
import asyncio
import sys
from base64 import urlsafe_b64encode
import hmac
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from polymarket.auth import BuilderApiKey
from polymarket.clients.async_secure import AsyncSecureClient
from polymarket.errors import PolymarketError, RateLimitError, UnexpectedResponseError, UserInputError
from polymarket.rfq import RfqRequestRejectedError
from polymarket.models.clob.api_key import ApiKeyCreds

ADDRESS = "0x" + "0" * 39 + "1"
SIG = bytes.fromhex("ab" * 64 + "1b")
CREDS = ApiKeyCreds(apiKey="fixture", secret="dGVzdC1zZWNyZXQ=", passphrase="mock")
BUILDER = BuilderApiKey(key="builder", secret="YnVpbGRlcg==", passphrase="stub")
ROOT = "https://combos-rfq-gateway-builder.polymarket.com"


def mac(key, value):
    return urlsafe_b64encode(hmac.digest(key, value, "sha256")).decode()


def problem(v):
    return (v.error.code, v.error.message) if v.error else ("-", "-")


def fmt(value):
    return "-" if value is None else format(value.normalize(), "f")


async def dispatch(s, op, p):
    if op in ("requestComboQuote", "acceptComboQuote"):
        params = dict(p)
        params["leg_position_ids"] = params.pop("legPositionIds")
        result = await s.request_combo_quote(**params)
        q = result.quote
        if op == "acceptComboQuote":
            a = await s.accept_combo_quote(q)
            return a.status, a.rfq_id, a.taker_order_hash or "-", a.reason or "-", *problem(a)
        if not q:
            return result.rfq_id, result.reason
        return (result.rfq_id, q.rfq_id, q.quote_id, q.direction, q.builder_code, q.expires_at, q.position_id,
                fmt(q.maker_amount), fmt(q.taker_amount), fmt(q.blended_price), fmt(q.total_required), fmt(q.net_receive))
    if op == "fetch_rfq_status":
        v = await s.fetch_rfq_status(rfq_id=p["rfqId"])
        return v.rfq_id, v.status, v.tx_hash or "-", v.taker_order_hash or "-", *problem(v)
    if op == "waitForComboFill":
        v = await s.wait_for_combo_fill(rfq_id=p["rfqId"], polling_interval=p["pollingIntervalMs"] / 1000,
                                        timeout=p.get("timeoutMs", 30_000) / 1000)
        return v.rfq_id, v.status, v.tx_hash or "-", *problem(v)
    raise AssertionError(op)


async def run(row, probe=None):
    steps, signatures = row["requests"].copy(), []

    def sign(*, full_message):
        assert full_message["domain"]["chainId"] == 137
        assert full_message["primaryType"] == "Order"
        assert int(full_message["message"]["timestamp"]) == 1700000000
        assert int(full_message["message"]["salt"]) == 42
        signatures.append(SIG)
        return SimpleNamespace(signature=SIG)

    def send(request):
        if str(request.url) == "https://clob.polymarket.com/auth/api-keys":
            return httpx.Response(200, json={"apiKeys": [CREDS.key]})
        if probe:
            probe["sent"] += 1
        step = steps.pop(0) if steps or not probe else row["requests"][1]
        assert str(request.url) == ROOT + step["path"]
        assert request.method == ("POST" if "body" in step else "GET")
        message = ("1700000000" + request.method + step["path"]).encode() + request.content
        assert request.headers["POLY_SIGNATURE"] == mac(b"test-secret", message)
        if "body" in step:
            assert json.loads(request.content) == json.loads(step["body"])
            assert request.headers["POLY_BUILDER_SIGNATURE"] == mac(b"builder", message)
        else:
            assert "POLY_BUILDER_API_KEY" not in request.headers
        if probe:
            probe["checked"] += 1
            if step["path"].endswith("/accept"):
                assert request.content == probe.setdefault("first", request.content)
                probe["attempts"] += 1
                assert probe["attempts"] <= 5, "unexpected retry loop"
                return httpx.Response(probe["status"], content=probe["body"],
                                      headers={"content-type": "application/json"})
        return httpx.Response(step.get("status", 200), json=step["response"])

    init = httpx.AsyncClient.__init__

    def offline(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(send)
        init(self, *args, **kwargs)

    signer = SimpleNamespace(address=ADDRESS, sign_typed_data=sign)
    with patch("time.time", return_value=1700000000), patch.object(httpx.AsyncClient, "__init__", offline), \
            patch("polymarket.clients.async_secure.Account.from_key", return_value=signer), \
            patch("polymarket._internal.actions.combo_rfq.secrets.randbits", return_value=42):
        s = await AsyncSecureClient.create(private_key="unused", wallet=ADDRESS, credentials=CREDS, api_key=BUILDER)
        async with s:
            try:
                fields = await dispatch(s, row["operation"], row["params"])
            except PolymarketError as err:
                if probe:
                    if not probe["attempts"]:
                        raise
                    if isinstance(err, UnexpectedResponseError):
                        fields = ("schema",)
                    elif isinstance(err, RateLimitError):
                        fields = ("rate_limit",)
                    elif isinstance(err, RfqRequestRejectedError):
                        fields = ("uncertain" if err.code == "rfq_outcome_unknown" else "rejected",)
                    else:
                        raise
                elif isinstance(err, UnexpectedResponseError):
                    assert row.get("invalid")
                    fields = ("schema",)
                elif isinstance(err, UserInputError):
                    assert row.get("rejection") == "input"
                    fields = ("input",)
                elif isinstance(err, RfqRequestRejectedError):
                    assert row.get("rejection") == "rejected"
                    fields = ("rejected", err.status, err.code)
                else:
                    raise
            if probe:
                assert probe["checked"] == probe["sent"] == probe["attempts"] + 1
                assert 1 <= probe["attempts"] <= 5
            assert not steps
            assert len(signatures) == int(row["operation"] == "acceptComboQuote")
            return fields


async def main():
    rows = json.loads(Path("fixtures/rfq_requests.json").read_text())
    if sys.argv[1:] == ["--uncertain"]:
        example = rows[6]
        assert example["operation"] == "acceptComboQuote" and len(example["requests"]) == 2
        for row in json.loads(Path("fixtures/rfq_uncertain.json").read_text()):
            assert row["operation"] == example["operation"]
            probe = dict(row, sent=0, checked=0, attempts=0)
            result = await run(example, probe)
            print(row["operation"], row["status"], probe["attempts"], result[0])
        return
    for row in rows:
        print(row["operation"], *(await run(row)))


asyncio.run(main())
