"""Replay CLOB rewards queries and margin-at-depth examples in Python."""
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from polymarket._internal.actions import rewards
from polymarket._internal.actions.orders.estimate import estimate_market_price_sync
from polymarket.errors import InsufficientLiquidityError, UnexpectedResponseError, UserInputError

data = json.loads(Path("fixtures/depth.json").read_text())
build = {
    "listCurrentRewards": rewards.build_list_current_rewards_request,
    "listMarketRewards": rewards.build_list_market_rewards_request,
    "listRewardMarkets": rewards.build_list_reward_markets_request,
    "fetchCurrentRebates": rewards.build_get_current_rebates_request,
}
parse = {
    "listCurrentRewards": rewards.parse_current_rewards_page,
    "listMarketRewards": rewards.parse_market_rewards_page,
    "listRewardMarkets": rewards.parse_reward_markets_page,
    "fetchCurrentRebates": rewards.parse_current_rebates,
}
project = {
    "listCurrentRewards": lambda r: [r.condition_id, r.sponsors_count, r.total_daily_rate, r.rewards_config[0].rate_per_day],
    "listMarketRewards": lambda r: [r.condition_id, r.tokens[0].asset_id, r.tokens[0].price, r.rewards_config[0].rate_per_day],
    "listRewardMarkets": lambda r: [r.market_id, r.event_id, r.one_day_price_change, r.volume_24hr, r.spread],
    "fetchCurrentRebates": lambda rs: [rs[0].maker_address, rs[0].rebated_fees_usdc] if rs else ["empty"],
}


def wire(values):
    if isinstance(values, tuple):
        return list(map(str, values))
    return [str(values).lower() if isinstance(values, bool) else str(values)]


for row in data["entries"]:
    op = row["operation"]
    params = {re.sub(r"(?<!^)(?=[A-Z])", "_", k).lower().replace("volume24hr", "volume_24hr"): v
              for k, v in row["params"].items()}
    path, query = build[op](**params)
    target = urlsplit(row["target"])
    assert path == target.path and {k: wire(v) for k, v in query.items()} == parse_qs(target.query), op
    result = parse[op](row["response"])
    if op.startswith("list"):
        assert result.has_more and result.next_cursor == "Yg=="
        result = result.items[0]
    fields = " ".join(map(str, project[op](result)))
    assert fields == row["expected"], fields
    try:
        parse[op](False)
    except UnexpectedResponseError:
        pass
    else:
        raise AssertionError(f"{op} accepted malformed data")
    if "--fields" in sys.argv:
        if not result:
            continue
        item = result if op.startswith("list") else result[0]
        print(json.dumps({"operation": op, "value": item.model_dump(mode="json")}))
    else:
        print(op, fields)


class Book:
    count = 0

    def __init__(self, variant):
        self.body = data["book"]
        if variant == "empty":
            self.body = dict(self.body, bids=[], asks=[])

    def get_json(self, path, *, params):
        self.count += 1
        assert path == "/book" and params == {"token_id": "7"}
        return self.body


for row in data["estimates"]:
    side, qty = row["side"], row["quantity"]
    params = {"asset_id": "7", "side": side, "amount" if side == "BUY" else "shares": qty}
    if not row.get("defaultOrderType"):
        params["order_type"] = row["orderType"]
    stub = Book(row.get("variant"))
    try:
        result = str(estimate_market_price_sync(SimpleNamespace(clob=stub), **params))
    except InsufficientLiquidityError:
        result = "illiquid"
    except UserInputError:
        result = "invalid"
    assert result == row["expected"], (row, result)
    assert stub.count == (0 if result == "invalid" else 1)
    if "--fields" not in sys.argv:
        print("estimateMarketPrice", side, qty, row["orderType"], result)
