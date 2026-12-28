"""Run under scripts/coverage-python. Supply only two implicit GET responses."""
import importlib.util
import json
from pathlib import Path
import re
import socket
import sys
from unittest.mock import patch

import httpx
import pytest

SCENARIOS = {
    "tests/unit/test_account_transport.py::test_secure_client_defaults_wallet_to_current_deposit_wallet": True,
    "tests/unit/test_secure_auth_sync.py::test_create_defaults_wallet_to_current_deposit_wallet": False,
}


class LocalRelayer:
    def __init__(self, payload):
        self.seen = set()
        self.payload = payload

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_call(self, item):
        if item.nodeid not in SCENARIOS:
            return (yield)

        def response(_client, request):
            url = request.url
            if (request.method != "GET" or request.content or url.scheme != "https"
                    or url.host != "relayer-v2.polymarket.com" or url.port not in (None, 443)
                    or url.path != "/deployed" or len(url.params.multi_items()) != 2
                    or url.params.get("type") != "WALLET" or url.userinfo
                    or not re.fullmatch("0x[0-9a-fA-F]{40}", url.params.get("address", ""))
                    or any(key.lower().startswith(("authorization", "poly_")) for key in request.headers)):
                pytest.fail("Unexpected relayer request in the wallet discovery test")
            if item.nodeid in self.seen:
                pytest.fail("Duplicate relayer request")
            self.seen.add(item.nodeid)
            return httpx.Response(200, json=self.payload, request=request)

        async def async_response(client, request):
            return response(client, request)

        if SCENARIOS[item.nodeid]:
            transport = patch.object(httpx.AsyncHTTPTransport, "handle_async_request", async_response)
        else:
            transport = patch.object(httpx.HTTPTransport, "handle_request", response)
        with transport:
            result = yield
        if item.nodeid not in self.seen:
            pytest.fail("Expected the relayer lookup")
        return result


def main():
    if [name for _, name in socket.if_nameindex()] != ["lo"]:
        raise SystemExit("The Python reference run requires a loopback-only network namespace.")
    source = importlib.util.find_spec("polymarket")
    if not source or not Path(source.origin).is_relative_to(Path.cwd() / "src"):
        raise SystemExit("Expected local reference source")
    rows = json.loads((Path(__file__).resolve().parents[1] / "fixtures/relay_inspection.json").read_text())
    fixture, = [r for r in rows if r["operation"] == "isWalletDeployed" and r["arg"] == "DEPOSIT_WALLET"
                and r["status"] == 200 and r["body"] == {"deployed": True}]
    plugin = LocalRelayer(fixture["body"])
    print("Loopback only. Two default wallet tests use the deployed-wallet fixture.", flush=True)
    targets = list(SCENARIOS) if sys.argv[1:] == ["--wallet-only"] else [
        "tests/unit", "--cov=polymarket", "--cov-branch", "--cov-report=json:python-coverage.json",
    ]
    code = pytest.main(["-q", "-m", "not integration and not metered", "--tb=short", *targets], plugins=[plugin])
    if code:
        return code
    if plugin.seen != SCENARIOS.keys():
        raise SystemExit("Missing relayer lookup")
    return 0


if __name__ == "__main__":
    sys.exit(main())
