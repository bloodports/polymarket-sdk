"""Use the pinned Python market model and its normal JSON envelope."""

from calendar import timegm
import json
from pathlib import Path
import sys
from time import perf_counter_ns

from polymarket.models.clob.market_events import parse_market_event

CASES = {"best_bid_ask": 1024, "last_trade_price": 1024, "price_change": 512, "book": 32}


def decode(raw, kind):
    item = parse_market_event(json.loads(raw))
    if item.type != kind or item.payload.timestamp is None:
        raise ValueError("unexpected message")
    return item.payload


def verify(p, kind):
    stamp = timegm(p.timestamp.utctimetuple()) * 1000 + p.timestamp.microsecond // 1000
    out = [kind, stamp, p.condition_id]
    if kind == "price_change":
        for c in p.price_changes:
            out.extend((c.asset_id, c.price, c.size, c.side, c.best_bid, c.best_ask))
    else:
        out.append(p.asset_id)
        if kind == "book":
            for row in p.bids + p.asks:
                out.extend((row.price, row.size))
        elif kind == "last_trade_price":
            out.extend((p.price, p.size, p.side, p.fee_rate_bps))
        else:
            out.extend((p.best_bid, p.best_ask, p.spread))
    print(*out)


def sample(rows, kind, count):
    total = 0
    for i in range(count):
        p = decode(rows[i % 32], kind)
        if kind == "book":
            n = len(p.bids) + len(p.asks)
        elif kind == "price_change":
            n = len(p.price_changes)
        else:
            n = 1
        total += p.timestamp.microsecond // 1000 + n
    return total


def main(command):
    if command == "ready":
        print("ready-a")
        return
    if command not in ("verify", "run"):
        raise ValueError("command")
    for kind, count in CASES.items():
        rows = Path(kind + ".ndjson").read_text().splitlines()
        if len(rows) != 32:
            raise ValueError("expected 32 frames")
        if command == "verify":
            for row in rows:
                verify(decode(row, kind), kind)
            continue
        for trial in range(33):
            start = perf_counter_ns()
            checksum = sample(rows, kind, count)
            elapsed = perf_counter_ns() - start
            if trial >= 8:
                print(kind, count, checksum, elapsed)


if __name__ == "__main__":
    main(sys.argv[1])
