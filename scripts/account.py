"""Replay synthetic authenticated requests using the pinned unified actions."""
from base64 import urlsafe_b64encode
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from urllib.parse import parse_qsl, urlsplit

from polymarket._internal.actions import account, order_heartbeats, rewards
from polymarket._internal.actions.orders import cancel
from polymarket._internal.hmac import build_hmac_signature
from polymarket.errors import RequestRejectedError, UnexpectedResponseError, UserInputError

builders = {
    "sendOrderHeartbeat": order_heartbeats.build_send_order_heartbeat_request,
    "cancelOrder": cancel.build_cancel_order_request,
    "cancelOrders": cancel.build_cancel_orders_request,
    "cancelMarketOrders": cancel.build_cancel_market_orders_request,
    "cancelAll": cancel.build_cancel_all_request,
    "cancelWalletOrders": cancel.build_cancel_wallet_orders_request,
    "cancelAllWalletOrders": cancel.build_cancel_all_wallet_orders_request,
    "fetchClosedOnlyMode": account.build_closed_only_mode_request,
    "fetchBalanceAllowance": account.build_balance_allowance_request,
    "listOpenOrders": account.build_list_open_orders_request,
    "fetchOrder": account.build_get_order_request,
    "listWalletOpenOrders": account.build_list_wallet_open_orders_request,
    "listAccountTrades": account.build_list_account_trades_request,
    "fetchNotifications": account.build_notifications_request,
    "dropNotifications": account.build_drop_notifications_request,
    "fetchOrderScoring": rewards.build_get_order_scoring_request,
    "fetchOrdersScoring": rewards.build_get_orders_scoring_request,
    "fetchRewardPercentages": rewards.build_get_reward_percentages_request,
    "listUserEarningsForDay": rewards.build_list_user_earnings_for_day_request,
    "fetchTotalEarningsForUserForDay": rewards.build_total_user_earnings_for_day_request,
    "listUserEarningsAndMarketsConfig": rewards.build_list_user_earnings_and_markets_config_request,
}
parsers = {
    "sendOrderHeartbeat": order_heartbeats.parse_order_heartbeat,
    **{op: cancel.parse_cancel_orders_response for op in builders if op.startswith("cancel")},
    "fetchClosedOnlyMode": account.parse_closed_only_mode,
    "fetchBalanceAllowance": account.parse_balance_allowance,
    "listOpenOrders": account.parse_open_orders_page,
    "fetchOrder": lambda body: account.parse_open_order(body, order_id="a"),
    "listWalletOpenOrders": account.parse_wallet_open_orders_page,
    "listAccountTrades": account.parse_account_trades_page,
    "fetchNotifications": account.parse_notifications,
    "dropNotifications": lambda _: None,
    "fetchOrderScoring": rewards.parse_order_scoring,
    "fetchOrdersScoring": rewards.parse_orders_scoring,
    "fetchRewardPercentages": rewards.parse_reward_percentages,
    "listUserEarningsForDay": rewards.parse_user_earnings_page,
    "fetchTotalEarningsForUserForDay": rewards.parse_total_user_earnings,
    "listUserEarningsAndMarketsConfig": rewards.parse_user_rewards_earnings_page,
}


def order(o):
    return [o.id, o.asset_id, o.price, o.size_matched, o.associate_trades[0]]


def micros(time):
    delta = time - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (delta.days * 86400 + delta.seconds) * 1000000 + delta.microseconds


def wire(value):
    return str(value).lower() if isinstance(value, bool) else str(value)


def cancellation(r):
    return [r.canceled[0], *next(iter(r.not_canceled.items()))]


project = {
    "sendOrderHeartbeat": lambda r: [r.heartbeat_id],
    **{op: cancellation for op in builders if op.startswith("cancel")},
    "fetchClosedOnlyMode": lambda v: [v],
    "fetchBalanceAllowance": lambda v: [v.balance, next(iter(v.allowances.values()))],
    "listOpenOrders": order,
    "fetchOrder": order,
    "listWalletOpenOrders": lambda o: [o.id, o.signer_address, o.maker_address],
    "listAccountTrades": lambda t: [t.id, t.asset_id, micros(t.matched_at), t.maker_orders[0].order_id],
    "fetchNotifications": lambda v: [v.id],
    "dropNotifications": lambda _: ["empty"],
    "fetchOrderScoring": lambda v: [v],
    "fetchOrdersScoring": lambda v: [v['a"b'], v["c"]],
    "fetchRewardPercentages": lambda v: next(iter(v.items())),
    "listUserEarningsForDay": lambda e: [e.condition_id, e.earnings],
    "fetchTotalEarningsForUserForDay": lambda e: [e.earnings, e.native_earnings, e.sponsored_earnings],
    "listUserEarningsAndMarketsConfig": lambda e: [e.earning_percentage, e.earnings[0].earnings],
}
synthetic = urlsafe_b64encode(b"test-secret").decode("ascii")
for case in json.loads(Path("fixtures/account.json").read_text()):
    op = case["operation"]
    params = {re.sub(r"(?<!^)(?=[A-Z])", "_", k).lower(): v for k, v in case["params"].items()}
    if op in {
        "fetchBalanceAllowance", "fetchNotifications", "dropNotifications",
        "fetchRewardPercentages", "listUserEarningsForDay",
        "fetchTotalEarningsForUserForDay", "listUserEarningsAndMarketsConfig",
    }:
        params["signature_type"] = 3
    path, query = builders[op](**params)
    target = urlsplit(case["target"])
    assert path == target.path, op
    method = "GET"
    if op in ("fetchOrdersScoring", "sendOrderHeartbeat"):
        method = "POST"
    if op.startswith("cancel") or op == "dropNotifications":
        method = "DELETE"
    body = ""
    if method == "POST" or op.startswith("cancel"):
        body = "" if query is None else json.dumps(query, separators=(",", ":"))
        query = {}
    assert method == case["method"] and body == case["body"], op
    assert {k: wire(v) for k, v in query.items()} == dict(parse_qsl(target.query)), op
    signature = build_hmac_signature(
        secret=synthetic, timestamp=1700000000, method=method, path=path, body=body
    )
    result = parsers[op](case["response"])
    if op.startswith("list"):
        assert not result.has_more and result.next_cursor is None, op
        result = result.items[0]
    elif isinstance(result, tuple):
        result = result[0]
    fields = " ".join(map(wire, project[op](result)))
    assert fields == case["expected"], (op, fields)
    if op != "dropNotifications":
        try:
            parsers[op](False)
        except UnexpectedResponseError:
            pass
        else:
            raise AssertionError(f"{op} accepted malformed data")
    if "--fields" in sys.argv:
        if not hasattr(result, "model_dump"):
            continue
        print(json.dumps({"operation": op, "value": result.model_dump(mode="json")}))
    else:
        print(op, fields, signature)

try:
    parsers["fetchOrder"](None)
except RequestRejectedError as error:
    assert error.status == 404
else:
    raise AssertionError("missing order")
for op, params in [
    ("listOpenOrders", {"asset_id": "3"}),
    ("listWalletOpenOrders", {"signer_addresses": []}),
    ("dropNotifications", {"ids": [], "signature_type": 3}),
    ("cancelOrders", {"order_ids": []}),
    ("cancelOrders", {"order_ids": ["a"] * 3001}),
    ("cancelMarketOrders", {}),
    ("cancelWalletOrders", {"order_ids": ["bad"]}),
    ("cancelWalletOrders", {"order_ids": ["0x" + "1" * 64] * 1001}),
]:
    try:
        builders[op](**params)
    except UserInputError:
        pass
    else:
        raise AssertionError(f"{op} accepted an invalid filter")

for wallet_type, signer_type in [("DEPOSIT_WALLET", "SESSION_KEY"), ("EOA", "OWNER")]:
    try:
        cancel.require_deposit_wallet_owner(SimpleNamespace(wallet_type=wallet_type, signer_type=signer_type))
    except UserInputError:
        pass
    else:
        raise AssertionError("wallet cancellation accepted an unauthorized signer")
