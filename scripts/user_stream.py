"""Parse the same user-channel wire messages and subscription changes with Python."""
from calendar import timegm
import json
from pathlib import Path

from polymarket._internal.streams.clob.user_protocol import (
    UserSubscription, build_initial_frame, derive_state, diff_state_frames, matcher_for,
)
from polymarket.models.clob.api_key import ApiKeyCreds
from polymarket.models.clob.user_events import parse_user_events


def micros(dt):
    return "-" if dt is None else timegm(dt.utctimetuple()) * 1_000_000 + dt.microsecond


def event(kind, p):
    values = [kind, p.id, p.condition_id.lower(), p.asset_id, p.side, format(p.price, "f"), micros(p.timestamp) // 1000]
    if kind == "order":
        values.extend((p.order_event_type, p.status or "-", format(p.original_size, "f"), format(p.size_matched, "f"),
                       micros(p.created_at), micros(p.expires_at), ",".join(p.associate_trades or ()) or "-"))
    else:
        values.extend((p.status, format(p.size, "f"), micros(p.matched_at), micros(p.updated_at),
                       p.fee_rate_bps if p.fee_rate_bps is not None else "-", p.trader_side or "-"))
        for m in p.maker_orders or ():
            values.extend((m.order_id, m.asset_id, m.side, m.price, m.matched_amount,
                           m.fee_rate_bps if m.fee_rate_bps is not None else "-"))
    return " ".join(map(str, values))


def state(markets):
    return derive_state([UserSubscription(tuple(markets))])


def check(row):
    if "initial" in row:
        keys = ApiKeyCreds(apiKey="fixture", secret="mock", passphrase="offline")
        frame = build_initial_frame(state(row["initial"]), keys)
        assert frame["auth"] == {"apiKey": keys.key, "secret": keys.secret, "passphrase": keys.passphrase}
        return frame["type"] + " " + (",".join(frame["markets"]) if "markets" in frame else "all")
    if "before" in row:
        frames = diff_state_frames(state(row["before"]), state(row["after"]))
        return json.dumps(frames, sort_keys=True, separators=(",", ":"))
    events, dropped = parse_user_events(row["frame"])
    matches = matcher_for(UserSubscription(tuple(row["markets"])))
    return " | ".join([str(dropped), *(event(e.type, e.payload) for e in events if matches(e))])


for row in json.loads(Path("fixtures/user_stream.json").read_text()):
    print(row["operation"], check(row))
