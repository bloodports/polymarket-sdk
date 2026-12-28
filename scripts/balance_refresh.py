"""Compose the Python request builders and parser using signed synthetic requests."""
import json
from pathlib import Path
from urllib.parse import urlencode

from polymarket._internal.actions import account
from polymarket._internal.hmac import build_hmac_signature
from polymarket.errors import UnexpectedResponseError


def run(row):
    params = row["params"]
    args = dict(asset_type=params["assetType"], signature_type=row["kind"],
                asset_id=params.get("assetId"), token_id=params.get("tokenId"))
    calls = []

    def record(builder):
        path, query = builder(**args)
        mac = build_hmac_signature(secret="dGVzdC1zZWNyZXQ=", timestamp=1700000000, method="GET", path=path)
        calls.append(path + "?" + urlencode(sorted(query.items())) + "#" + mac)

    if row["operation"] == "updateBalanceAllowance":
        record(account.build_update_balance_allowance_request)
    if row["refresh"] == 200:
        record(account.build_balance_allowance_request)
    if row["refresh"] != 200 or row["read"] != 200:
        out = "rejected:" + str(row["refresh"] if row["refresh"] != 200 else row["read"])
    else:
        try:
            b = account.parse_balance_allowance(row["body"])
            out = " ".join([str(b.balance), *(f"{k.lower()}={v}" for k, v in b.allowances.items())])
        except UnexpectedResponseError:
            out = "schema"
    assert out == row["out"]
    print(row["operation"], *calls, out)


for case in json.loads(Path("fixtures/balance_refresh.json").read_text()):
    run(case)
