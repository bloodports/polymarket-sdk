"""Cross-check full-accuracy price history with Python's Polybolt decoder."""
from calendar import timegm
import json
from pathlib import Path

from polymarket._internal.streams.realtime.protocol import parse_price_event, refresh_snapshot


def ms(dt):
    return None if dt is None else timegm(dt.utctimetuple()) * 1000 + dt.microsecond // 1000


def display(value):
    if value is None:
        return "-"
    if isinstance(value, bool):
        return str(value).lower()
    return str(getattr(value, "value", value))


def check(frames):
    snapshot = None
    for frame in frames:
        event = parse_price_event(frame)
        if event is None:
            return "drop"
        snapshot = refresh_snapshot(snapshot, event)
    return event_text(event if len(frames) == 1 else snapshot)


def event_text(e):
    p = e.payload
    values = [
        e.topic.replace("prices.", "price."), ms(e.timestamp), e.seq, e.dropped, p.symbol.lower(), p.source,
        getattr(p, "market_status", None), getattr(p, "window_seconds", None), ms(getattr(p, "received_at", None)),
        getattr(p, "is_carried_forward", None), e.type,
    ]
    values.extend(f"{ms(x.timestamp)}={x.value:f}" for x in getattr(p, "data", (p,)))
    return " ".join(map(display, values))


if __name__ == "__main__":
    for row in json.loads(Path("fixtures/price_stream.json").read_text()):
        print(row["operation"], check(row["frames"]))
