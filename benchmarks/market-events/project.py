"""Decode each frame with the Python SDK's CLOB protocol."""
from calendar import timegm
from decimal import Decimal
import json
from pathlib import Path
import sys

from polymarket._internal.streams.clob import market_protocol


if not Path(market_protocol.__file__).resolve().is_relative_to(Path(sys.argv[1]) / "src/polymarket"):
    raise SystemExit("Use the Python SDK installed from this checkout in editable mode")


def scalar(x):
    if x is None:
        return None
    if isinstance(x, bool):
        return str(x).lower()
    if isinstance(x, Decimal):
        return format(x, "f")
    return str(x)


def cursor(x):
    return [x.epoch, x.value] if x else [None, None]


def levels(rows):
    return [len(rows), *(v for level in rows for v in (level.price, level.size))]


def fields(kind, p):
    if kind == "book":
        return [p.asset_id, *cursor(p.sequence), p.hash, p.tick_size, p.min_order_size, p.last_trade_price, p.neg_risk,
                *levels(p.bids), *levels(p.asks)]
    if kind == "price_change":
        return [v for x in p.price_changes for v in
                (x.asset_id, x.side, x.price, x.size, *cursor(x.sequence), x.hash, x.best_bid, x.best_ask)]
    if kind == "last_trade_price":
        return [p.asset_id, p.side, p.price, p.size, p.fee_rate_bps, p.transaction_hash]
    if kind == "best_bid_ask":
        return [p.asset_id, p.best_bid, p.best_ask, p.spread]
    if kind == "new_market":
        return [p.id, p.question, p.slug, len(p.asset_ids), *p.asset_ids, *p.outcomes]
    if kind == "tick_size_change":
        return [p.asset_id, p.old_tick_size, p.new_tick_size]
    if kind == "market_resolved":
        return [p.id, p.winning_asset_id, p.winning_outcome]
    raise ValueError("Unknown market message")


for i, raw in enumerate(Path("frames.ndjson").read_text().split("\n")):
    if raw == "PONG":
        continue
    events, dropped = market_protocol.parse_events(json.loads(raw))
    if dropped:
        raise ValueError(f"Python rejected an event in frame {i}")
    for e in events:
        p = e.payload
        dt = p.timestamp
        stamp = timegm(dt.utctimetuple())*1000 + dt.microsecond//1000 if dt is not None else None
        row = (i, e.type, p.market, p.condition_id, stamp, *fields(e.type, p))
        print(json.dumps(list(map(scalar, row)), separators=(",", ":")))
