"""Request and response comparisons for the Data API v2 actions."""
from calendar import timegm
from pathlib import Path
import json
import re
import sys
from urllib.parse import parse_qs, urlsplit

from polymarket._internal.actions import data
from polymarket.errors import UnexpectedResponseError


def epoch(dt):
    return timegm(dt.utctimetuple())


def snake(key):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", key).lower()


def arguments(op, params):
    args = {snake(k): v for k, v in params.items() if k != "pageSize"}
    if args.get("window") == "full":
        del args["window"]
        args["full_history"] = True
    elif isinstance(args.get("window"), dict):
        args.update(args.pop("window"))
    if op == "listActivity":
        args["activity_types"] = args.pop("type")
    for key in ("event_id", "event_ids"):
        if key in args:
            args[key] = list(map(int, args[key]))
    return args


def normalize(params):
    query = {}
    for key, value in (params or {}).items():
        if value is not None:
            if key in ("condition_id", "conditionId"):
                key = "condition"
            assert key not in query
            query[key] = [str(value).lower() if isinstance(value, bool) else str(value)]
    return query


PROJECT = {
    "listTrades": lambda t: [t.asset_id, t.side, t.size, t.price, epoch(t.timestamp)],
    "listActivity": lambda a: [a.type, a.side, a.shares, a.amount, a.price, a.asset_id],
    "listPositions": lambda p: [p.asset_id, p.total_pnl, p.entry_fees_usdc, p.metadata.instrument.index, p.opposite_asset_id],
    "fetchPortfolioValue": lambda v: [v.wallet, v.value],
    "fetchUserPnl": lambda p: [p.interval, p.fidelity, p.source_fidelity, p.points[0].realized_pnl,
                               p.points[0].maker_rebate, p.points[0].trade_count],
    "fetchUserVolume": lambda v: [v.volume, v.volume_usdc, v.trade_count],
    "fetchUserStats": lambda u: [u.traded_market_count, u.biggest_win, u.views, u.all_time_pnl.realized_pnl],
    "listMarketHolders": lambda h: [h.asset_id, h.holders[0].amount, h.holders[0].total_pnl],
    "fetchOpenInterest": lambda o: [o.condition_id, o.value],
    "listPriceHistory": lambda h: [epoch(h.timestamp), h.price, h.resolution_seconds],
    "fetchTokenReferences": lambda r: [r.asset_id, r.module, r.outcome_index, r.opposite_asset_id, r.event_id],
    "fetchEventLiveVolume": lambda v: [v.taker_volume_total, v.markets[0].taker_volume],
    "fetchResolutions": lambda r: [r.status, r.price, r.proposed_price, r.reproposed_price, r.log_index,
                                   *(int(p * 1_000_000) for p in r.payouts), r.last_updated_at.isoformat().replace("+00:00", "Z")],
    "listBuilderLeaderboard": lambda b: [b.rank, b.builder_name, b.volume, b.active_users, b.builder_code],
    "fetchBuilderVolume": lambda b: [b.bucket_date, b.builder_name, b.volume, b.active_users],
    "listTraderLeaderboard": lambda t: [t.rank, t.user_name, t.pnl, t.volume],
    "fetchTraderLeaderboardStanding": lambda s: [s.pnl_rank, s.user_name, s.pnl, s.volume],
    "listBiggestWinners": lambda w: [w.rank, w.kind, w.asset_id, w.pnl, epoch(w.resolved_at)],
}


for row in json.loads(Path("fixtures/data.json").read_text()):
    op, params, paging = row["operation"], row["params"], row["paging"]
    name = {"fetchOpenInterest": "get_open_interests", "fetchBuilderVolume": "get_builder_volumes"}.get(
        op, snake(op).replace("fetch_", "get_"))
    build = getattr(data, name + "_spec", None) or getattr(data, "build_" + name + "_spec")
    spec = build(**arguments(op, params))
    url = urlsplit(row["target"])
    assert url.path == spec.path, (op, spec.path, url.path)
    query = normalize(spec.base_params if paging else spec.params)
    if paging:
        query["limit"] = [str(params.get("pageSize", 100))]
    assert query == parse_qs(url.query), (op, query, url.query)
    parse = spec.parse_page if paging else spec.parse
    value = parse(row["response"])
    if paging:
        assert value.server_next_cursor == "a+/="
        value = value.items
    item = value[0] if isinstance(value, (tuple, list)) else value
    if "--fields" in sys.argv:
        print(json.dumps({"operation": op, "value": item.model_dump(mode="json")}))
        continue
    fields = PROJECT[op](item)
    text = " ".join("-" if x is None else str(x) for x in fields)
    assert text == row["expected"], (op, text, row["expected"])
    malformed = {}
    if paging:
        malformed = {**row["response"], "pagination": {**row["response"]["pagination"], "has_more": False}}
    try:
        parse(malformed)
    except UnexpectedResponseError:
        pass
    else:
        raise AssertionError(f"{op} accepted malformed response")
    print(op, text)
