"""Expand reward configs and project actual public account response types."""
import json

TYPES = ("Reward", "Rebate", "DailyEarning", "TotalEarning", "MarketEarnings")
OPERATIONS = {
    "listUserEarningsForDay", "fetchTotalEarningsForUserForDay", "listUserEarningsAndMarketsConfig",
}


def populate(work):
    depth = work / "fixtures/depth.json"
    cases = json.loads(depth.read_text())
    cases["estimates"] = []
    cases["entries"] = [row for row in cases["entries"] if row["response"] is not None]
    for row in cases["entries"]:
        if row["operation"].startswith("list"):
            item = row["response"]["data"][0]
            item["rewards_config"][0]["end_date"] = 1798329600001
            if row["operation"] == "listRewardMarkets":
                item["end_date"] = "2026-12-27T00:00:00.001Z"
                directory = item
    depth.write_text(json.dumps(cases))

    account = work / "fixtures/account.json"
    rows = [r for r in json.loads(account.read_text()) if r["operation"] in OPERATIONS]
    for row in rows:
        if row["operation"] == "listUserEarningsAndMarketsConfig":
            market = row["response"]["data"][0]
            market["tokens"] = directory["tokens"]
            market["rewards_config"] = directory["rewards_config"]
    account.write_text(json.dumps(rows))


def program():
    return r'''
priv fn reward_samples() needs { std.sys.Fs, std.sys.Stdio } fails { std.sys.IoError, std.Malformed, polymarket.Error } {
    let doc = discover.replay.parse(std.sys.Fs.read_text("fixtures/depth.json")?)?
    let rows = discover.replay.need(doc.root().get("entries"))?
    let it = rows.elems()
    while it.next(rows) is .Some(row) {
        let op = discover.replay.read(row, "operation")?
        let item = match discover.depth.sample(row)? {
            .Current(x) => encode_Reward(x),
            .Market(x) => encode_Reward(x),
            .Listing(x) => encode_Reward(x),
            .Rebate(x) => encode_Rebate(x),
            .Empty => fail polymarket.Error.Schema("empty reward fixture"),
        }
        std.sys.Stdio.write_out("{\"operation\":\"$op\",\"value\":$item}\n")?
    }
}

priv fn account_samples() needs { std.sys.Fs, std.sys.Stdio } fails { std.sys.IoError, std.Malformed, polymarket.Error } {
    let doc = discover.replay.parse(std.sys.Fs.read_text("fixtures/account.json")?)?
    let rows = doc.root()
    let it = rows.elems()
    while it.next(rows) is .Some(row) {
        let op = discover.replay.read(row, "operation")?
        let item = match discover.account.sample(row)? {
            .DailyEarning(x) => encode_DailyEarning(x),
            .TotalEarning(x) => encode_TotalEarning(x),
            .MarketEarnings(x) => encode_MarketEarnings(x),
            _ => fail polymarket.Error.Schema("unexpected account sample"),
        }
        std.sys.Stdio.write_out("{\"operation\":\"$op\",\"value\":$item}\n")?
    }
}
'''
