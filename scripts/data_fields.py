"""Generate independent public-value projections for Data v2 varied responses."""
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
import json

SAMPLES = ("Trade", "Activity", "Position", "PortfolioValue", "PnlSeries", "UserVolume",
           "UserStats", "Holders", "OpenInterest", "Point", "Reference", "Volume",
           "Resolution", "Builder", "BuilderVolume", "Trader", "Standing", "Winner")


EXTRA = ("Book", "LastTrade", "AssetTrade")


def program():
    arms = "\n".join(f"        .{n}(x) => encode_{n}(x)," for n in SAMPLES)
    return r'''
priv fn trade_side(value: polymarket.TradeSide) -> str {
    match value {
        .Buy => "\"BUY\"",
        .Sell => "\"SELL\"",
        .Unknown(s) => std.json.encode(s),
    }
}
priv fn activity_details(value: polymarket.ActivityDetails) -> str {
    match value {
        .Trade { condition_id, asset_id, price, side, combo } => {
            let pair = "\"condition_id\":\"${condition_id.text()}\",\"asset_id\":\"${asset_id.text()}\""
            "{\"Trade\":{$pair,\"side\":${trade_side(side)},\"combo\":$combo,\"price\":\"${price.text()}\"}}"
        },
        .Directional { event: .Some(e), .. } => "{\"Directional\":{\"event\":\"${e.text()}\"}}",
        _ => "null",
    }
}
priv fn winning_position(v: polymarket.WinningPosition) -> str {
    match v {
        .Market { condition_id, asset_id, slug, event_id } => {
            let pair = "\"condition_id\":\"${condition_id.text()}\",\"asset_id\":\"${asset_id.text()}\""
            "{\"kind\":\"market\",\"Market\":{$pair,\"slug\":${std.json.encode(slug)},\"event_id\":${std.json.encode(event_id)}}}"
        },
        .Combo { condition_id, position_id } => {
            "{\"kind\":\"combo\",\"Combo\":{\"condition_id\":\"${condition_id.text()}\",\"position_id\":\"${position_id.text()}\"}}"
        },
        .Unknown { raw_json, .. } => raw_json.clone(),
    }
}
priv fn data_value(item: discover.data.Sample) -> str {
    match item {
''' + arms + r'''
    }
}
priv fn data_samples() needs { std.sys.Fs, std.sys.Stdio } fails { std.sys.IoError, std.Malformed, polymarket.Error } {
    let doc = discover.replay.parse(std.sys.Fs.read_text("fixtures/data.json")?)?
    let rows = doc.root()
    let it = rows.elems()
    while it.next(rows) is .Some(row) {
        let op = discover.replay.read(row, "operation")?
        let target = discover.replay.read(row, "target")?
        let body = discover.replay.raw(row, "response")?
        let item = data_value(discover.data.sample(op, target, body)?)
        std.sys.Stdio.write_out("{\"operation\":\"$op\",\"value\":$item}\n")?
    }
    let wire = discover.replay.parse(std.sys.Fs.read_text("fixtures/wire.json")?)?
    let cases = wire.root()
    let entries = cases.elems()
    while entries.next(cases) is .Some(row) {
        let op = discover.replay.read(row, "operation")?
        let item = match discover.wire.sample(row, "response", op)? {
            .LastTrade(.Some(v)) => encode_LastTrade(v),
            .LastTrade(.None) => "null",
            .AssetTrade(v) => encode_AssetTrade(v),
            .Book(v) => encode_Book(v),
            _ => continue,
        }
        std.sys.Stdio.write_out("{\"operation\":\"$op\",\"value\":$item}\n")?
    }
}
'''


def populate_data(work):
    # Populate optionals while keeping the original sentinel and null cases
    # in the normal test suite. Variants reuse the same request and envelope.
    def merge(obj, patch):
        for key, value in patch.items():
            if isinstance(value, dict):
                merge(obj[key], value)
            elif isinstance(value, list):
                merge(obj[key][0], value[0])
            else:
                obj[key] = value

    def first(row):
        data = row["response"]["data"]
        return data[0] if isinstance(data, list) else data

    path = work / "fixtures/data.json"
    cases = json.loads(path.read_text())
    extra = json.loads((work / "fixtures/data-models.json").read_text())
    by_op = {r["operation"]: r for r in cases}
    for op, patch in extra["populated"].items():
        merge(first(by_op[op]), patch)
    for variant in extra["variants"]:
        row = deepcopy(by_op[variant["operation"]])
        data = first(row)
        for key in variant.get("remove", []):
            del data[key]
        merge(data, variant["override"])
        cases.append(row)
    path.write_text(json.dumps(cases))
