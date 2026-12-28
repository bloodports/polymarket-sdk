"""Verify the L1 request sequence with synthetic proof bytes and no signer."""
from pathlib import Path
import json

from polymarket._internal.actions import auth
from polymarket._internal.l1_auth import ApiKeyAuthSignature
from polymarket.errors import RequestRejectedError, UnexpectedResponseError

proof = ApiKeyAuthSignature(address="0x" + "0" * 39 + "1", nonce=9,
                            signature="0x" + "ab" * 64 + "1b", timestamp=1700000000)


class Fixture:
    def __init__(self, script):
        self.steps = script.copy()

    def request(self, method, path, headers):
        step = self.steps.pop(0)
        assert method == step["method"] and path == step["path"]
        assert headers == {f"POLY_{k.upper()}": str(getattr(proof, k)) for k in ("nonce", "timestamp", "address", "signature")}
        if step["status"] >= 400:
            raise RequestRejectedError("fixture", status=step["status"])
        return step["body"]

    def get_json(self, path, headers):
        return self.request("GET", path, headers)

    def post_json(self, path, headers):
        return self.request("POST", path, headers)


operations = {
    "createApiKey": auth.create_api_key_sync,
    "deriveApiKey": auth.derive_api_key_sync,
    "createOrDeriveApiKey": auth.create_or_derive_api_key_sync,
}
for case in json.loads(Path("fixtures/key_exchange.json").read_text()):
    client = Fixture(case["requests"])
    try:
        v = operations[case["operation"]](client, proof)
        assert v.key == "fixture" and v.secret == "dGVzdC1zZWNyZXQ=" and v.passphrase == "mock"
        result = "proof"
    except UnexpectedResponseError:
        result = "schema"
    except RequestRejectedError as exc:
        result = f"api {exc.status}"
    assert not client.steps and result == case["expected"]
    print(case["operation"], len(case["requests"]), result)
