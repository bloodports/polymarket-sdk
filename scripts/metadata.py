"""Replay the same public CLOB requests through the pinned Python parsers."""
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

from polymarket._internal.actions.orders import market_data as data
from polymarket.errors import RequestRejectedError, UnexpectedResponseError, UserInputError

actions = {
    "fetchTickSize": (data.fetch_tick_size_sync, "token_id"),
    "fetchNegRisk": (data.fetch_neg_risk_sync, "token_id"),
    "resolveConditionByToken": (data.resolve_condition_by_token_sync, "token_id"),
    "fetchMarketInfo": (data.fetch_market_info_sync, "condition_id"),
    "fetchBuilderFeeRates": (data.fetch_builder_fee_rates_sync, "builder_code"),
}


def run(row):
    calls = []

    def get(path, params=None):
        calls.append(path + ("?" + urlencode(params) if params else ""))
        if row["status"] >= 400:
            raise RequestRejectedError("fixture", status=row["status"])
        return row["body"]

    ctx = SimpleNamespace(clob=SimpleNamespace(get_json=get))
    op = row["operation"]
    action, key = actions[op]
    try:
        reply = action(ctx, **{key: row["arg"]})
        if op == "fetchMarketInfo":
            out = " ".join((str(reply.tick_size), str(reply.neg_risk).lower(), str(reply.fee_info.rate),
                            str(reply.fee_info.exponent), ",".join(sorted(reply.asset_ids))))
        elif op == "fetchBuilderFeeRates":
            out = f"{reply.maker} {reply.taker}"
        else:
            out = str(reply).lower() if isinstance(reply, bool) else str(reply)
    except UnexpectedResponseError:
        out = "schema"
    except UserInputError:
        out = "input"
    except RequestRejectedError as exc:
        out = f"rejected:{exc.status}"
    assert calls == [row["route"]]
    assert out == row["out"], (op, out, row["out"])
    print(op, row["route"], out)


for case in json.loads(Path("fixtures/metadata.json").read_text()):
    run(case)
