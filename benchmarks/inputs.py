"""Deterministic public CLOB messages, no exchange or account data."""

from hashlib import sha256
import json

ROWS = 32
SAMPLES = 25
WARMUP = 8
KINDS = ("best_bid_ask", "last_trade_price", "price_change", "book")
BATCH = (1024, 1024, 512, 32)
LEVELS = (1, 1, 2, 128)
START_MS = 1_780_000_000_000


def px(i):
    return f"0.{i:03d}"


def frames(i):
    market = "0x" + f"{0xC10B0000 + i:064x}"
    yes, no = (str(10**76 + 2 * i + n) for n in (1, 2))
    header = dict(market=market, timestamp=str(START_MS + i))
    token = dict(asset_id=yes, **header)
    bid = 451 + i
    tick = 2
    qty = f"{25 + i}.012345"
    yield dict(event_type="best_bid_ask", **token, best_bid=px(bid), best_ask=px(bid + tick), spread=px(tick))
    yield dict(
        event_type="last_trade_price",
        **token,
        price=px(bid),
        size=qty,
        side="SELL" if i % 2 else "BUY",
        fee_rate_bps="20",
    )
    yield dict(
        event_type="price_change",
        **header,
        price_changes=[
            dict(
                asset_id=yes, price=px(bid), size=qty, side="BUY", best_bid=px(bid), best_ask=px(bid + tick)
            ),
            dict(
                asset_id=no,
                price=px(1000 - bid),
                size=qty,
                side="SELL",
                best_bid=px(1000 - bid - tick),
                best_ask=px(1000 - bid),
            ),
        ],
    )
    yield dict(
        event_type="book",
        **token,
        bids=[dict(price=px(bid - 63 + j), size=f"{100 + j + i}.123456") for j in range(64)],
        asks=[dict(price=px(bid + tick + 63 - j), size=f"{200 + j + i}.654321") for j in range(64)],
    )


def values(item, *keys):
    return [item[key] for key in keys]


def projection(x):
    out = values(x, "event_type", "timestamp", "market")
    kind = x["event_type"]
    if kind == "price_change":
        for c in x["price_changes"]:
            out.extend(values(c, "asset_id", "price", "size", "side", "best_bid", "best_ask"))
    else:
        out.append(x["asset_id"])
        if kind == "book":
            for level in x["bids"] + x["asks"]:
                out.extend(values(level, "price", "size"))
        elif kind == "last_trade_price":
            out.extend(values(x, "price", "size", "side", "fee_rate_bps"))
        elif kind == "best_bid_ask":
            out.extend(values(x, "best_bid", "best_ask", "spread"))
        else:
            raise ValueError(kind)
    return " ".join(out)


def write(root):
    rows = [list(frames(i)) for i in range(ROWS)]
    expected, meta = [], {}
    for k, name in enumerate(KINDS):
        messages = [row[k] for row in rows]
        payload = "\n".join(json.dumps(x, separators=(",", ":")) for x in messages).encode()
        (root / (name + ".ndjson")).write_bytes(payload)
        expected.extend(map(projection, messages))
        total = sum((int(x["timestamp"]) % 1000) + LEVELS[k] for x in messages) * (BATCH[k] // ROWS)
        meta[name] = dict(
            messages=ROWS,
            bytes=len(payload),
            sha256=sha256(payload).hexdigest(),
            frames_per_sample=BATCH[k],
            checksum=total,
        )
    return expected, meta
