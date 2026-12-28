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
from polymarket.errors import RequestRejectedError, UnexpectedResponseError, UserInputError
from polymarket.models.clob.api_key import ApiKeyCreds

ADDRESS = "0x" + "0" * 39 + "1"
SIG = bytes.fromhex("ab" * 64 + "1b")
CREDS = ApiKeyCreds(apiKey="fixture", secret="dGVzdC1zZWNyZXQ=", passphrase="mock")


def mac(method, path):
    raw = ("1700000000" + method + path).encode()
    return urlsafe_b64encode(hmac.digest(b"test-secret", raw, "sha256")).decode()


def check_environment(env):
    expected = json.loads(Path("fixtures/environments.json").read_text())["production"]
    fields = {
        "chainId": "chain_id",
        "clob.market.ws": "clob_market_ws_url",
        "clob.rest": "clob_url",
        "clob.user.ws": "clob_user_ws_url",
        "combos.builderGateway.rest": "builder_gateway_url",
        "combos.collateralReturn.rest": "collateral_return_url",
        "combos.rest": "rfq_url",
        "combos.ws": "rfq_quoter_ws_url",
        "contracts.autoRedeemOperator": "auto_redeem_operator",
        "contracts.binaryModule": "binary_module",
        "contracts.collateralAdapter": "collateral_adapter",
        "contracts.collateralToken": "collateral_token",
        "contracts.combinatorialModule": "combinatorial_module",
        "contracts.conditionalTokens": "conditional_tokens",
        "contracts.exchangeV3": "exchange_v3",
        "contracts.negRiskAdapter": "neg_risk_adapter",
        "contracts.negRiskCollateralAdapter": "neg_risk_collateral_adapter",
        "contracts.negRiskExchange": "neg_risk_exchange",
        "contracts.negRiskModule": "neg_risk_module",
        "contracts.perpsDepositContract": "perps_deposit_contract",
        "contracts.positionManager": "position_manager",
        "contracts.protocolV2Router": "protocol_v2_router",
        "contracts.relayHub": "relay_hub",
        "contracts.safeMultisend": "safe_multisend",
        "contracts.safeMultisendCallOnly": "safe_multisend_call_only",
        "contracts.standardExchange": "standard_exchange",
        "data.rest": "data_url",
        "gamma.rest": "gamma_url",
        "perps.rest": "perps_url",
        "perps.ws": "perps_ws_url",
        "realtime.ws": "realtime_ws_url",
        "relayer.rest": "relayer_url",
        "relayerMaxPolls": "relayer_max_polls",
        "relayerPollFrequencyMs": "relayer_poll_frequency_ms",
        "rpc": "rpc_url",
        "sports.ws": "sports_ws_url",
        "walletDerivation.depositWalletBeacon": "wallet_derivation.deposit_wallet_beacon",
        "walletDerivation.depositWalletFactory": "wallet_derivation.deposit_wallet_factory",
        "walletDerivation.depositWalletImplementation": "wallet_derivation.deposit_wallet_implementation",
        "walletDerivation.proxyFactory": "wallet_derivation.proxy_factory",
        "walletDerivation.proxyImplementation": "wallet_derivation.proxy_implementation",
        "walletDerivation.safeFactory": "wallet_derivation.safe_factory",
        "walletDerivation.safeInitCodeHash": "wallet_derivation.safe_init_code_hash",
    }
    for key, path in fields.items():
        value = env._config
        for part in path.split("."):
            value = getattr(value, part)
        assert expected[key] == str(value).lower(), key


async def replay(row):
    op, mode = row["operation"], row["mode"]
    requests, signatures = row["requests"].copy(), []
    nonce = 9 if mode in ("fresh", "conflict") else 0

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
                check_environment(s.environment)
                return s.environment.name
            if op in ("signer", "wallet", "wallet_type"):
                return getattr(s, op)
            v = await getattr(s, op)()
            if op == "fetch_api_keys":
                return " ".join(v) or "empty"
            if op == "create_builder_api_key":
                return v.key
            if op == "fetch_builder_api_keys":
                if not v:
                    return "empty"
                dates = [str(timegm(t.utctimetuple()) * 1000 + t.microsecond // 1000)
                         for t in (v[1].created_at, v[1].revoked_at) if t]
                return " ".join([v[0].key, v[1].key, *dates])
            return "ok"
        except RequestRejectedError as exc:
            if op == "beginAuthentication" and exc.status == 403:
                return "denied"
            return f"api {exc.status}"
        except UnexpectedResponseError:
            return "schema"
        except UserInputError:
            return "invalid"
        finally:
            if s:
                await s.close()
            assert not requests, op


async def main():
    for row in json.loads(Path("fixtures/client_auth.json").read_text()):
        result = await replay(row)
        assert result == row.get("pythonExpected", row["expected"]), row["operation"]
        print(row["operation"], result)


asyncio.run(main())
