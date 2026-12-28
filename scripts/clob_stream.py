"""Execute the Python market protocol on the same recorded inputs."""
from calendar import timegm
from pathlib import Path
import json

from polymarket._internal.streams.clob.market_protocol import (
    MarketServerState,
    MarketSubscription,
    diff_state_frames,
    match_for,
    parse_events,
)


def sequence(s):
    return f"{s.epoch}/{s.value}" if s else "-"


def state(s):
    return MarketServerState(tuple(s["assetsIds"]), s["customFeatureEnabled"])


def output(x):
    return str(x).lower() if isinstance(x, bool) else str(x)


def project(kind, p):
    if kind == "book":
        return p.asset_id, p.bids[0].price, p.bids[0].size, sequence(p.sequence), p.hash or "-", p.tick_size
    if kind == "price_change":
        c = p.price_changes[-1]
        return c.asset_id, c.side, c.price, c.size, sequence(c.sequence)
    if kind == "last_trade_price":
        return p.asset_id, p.side, p.price, p.size if p.size is not None else "-", p.fee_rate_bps, p.transaction_hash
    if kind == "tick_size_change":
        return p.asset_id, p.old_tick_size, p.new_tick_size
    if kind == "best_bid_ask":
        return p.asset_id, p.best_bid, p.best_ask, p.spread
    if kind == "new_market":
        return p.id, p.asset_ids[1], p.event_message.id, p.line, p.fees_enabled
    assert kind == "market_resolved"
    return p.id, p.winning_asset_id, p.winning_outcome, p.tags[0]


def check(row):
    if "before" in row:
        sent = diff_state_frames(state(row["before"]), state(row["after"]))
        return json.dumps(sent, separators=(",", ":"), sort_keys=True)
    parsed, dropped = parse_events(row["frame"])
    if dropped:
        return "dropped"
    (event,) = parsed
    field = "condition_id" if event.type == "new_market" else "market"
    assert event.payload.condition_id == row["frame"].get(field)
    dt = event.payload.timestamp
    stamp = row["frame"].get("timestamp")
    if stamp is None or stamp == "":
        assert dt is None
    else:
        assert timegm(dt.utctimetuple()) * 1000 + dt.microsecond // 1000 == int(stamp)
    matches = [match_for(MarketSubscription(("1",), flag))(event) for flag in (False, True)]
    return " ".join(map(output, (event.type, *project(event.type, event.payload), *matches)))


for row in json.loads(Path("fixtures/clob_stream.json").read_text()):
    actual = check(row)
    assert actual == row.get("python_expected", row["expected"]), actual
    print(row["operation"], actual)
