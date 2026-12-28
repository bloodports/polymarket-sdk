"""Expand reward configs and project actual public account response types."""
import json

TYPES = ("Reward", "Rebate", "DailyEarning", "TotalEarning", "MarketEarnings", "OpenOrder", "WalletOrder",
         "AccountTrade", "Notification", "OrderNotice", "MarketNotice", "Payout", "Comment", "Redemption",
         "ComboRedemption", "TierUpgrade")
ORDERS = {"listAccountTrades", "listOpenOrders", "listWalletOpenOrders", "fetchOrder", "fetchNotifications"}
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
    # Keep the same request and vary individual typed order and notification payloads.
    for row in json.loads(account.read_text()):
        op = row["operation"]
        if op not in ORDERS:
            continue
        if op == "fetchNotifications":
            data = json.loads((work / "fixtures/notification-models.json").read_text())
            for kind, label in enumerate(data["kinds"], start=1):
                sample = dict(row["response"][0], type=kind, payload=data["payloads"][label])
                rows.append(dict(row, response=[sample]))
            continue
        item = row["response"] if op == "fetchOrder" else row["response"]["data"][0]
        if op == "listAccountTrades":
            item["maker_orders"][0]["fee_rate_bps"] = "0.375"
            item["transaction_hash"] = "0x" + "d" * 64
        else:
            item["expiration"] = "1777996999"
            item["owner"] = "fixture"
        rows.append(row)
    account.write_text(json.dumps(rows))


def notice_path(kind, field, dest):
    """Choose the variant actually decoded by Blood when two payloads share a key."""
    if field == "type":
        return ["detail", "kind"]
    if not field.startswith("payload."):
        return dest
    if (field == "payload.reward" and kind != 5) or (field == "payload.amount" and kind == 5):
        return None
    names = dest[2:]
    if kind in (9, 10) and field in ("payload.proxyWallet", "payload.amount", "payload.transactionHash"):
        names.insert(0, "payout")
    if kind == 9 and field == "payload.marketSlug":
        names = ["slug"]
    return ["detail", "payload", *names]


def program():
    return r'''
priv fn notice(v: polymarket.Notice) -> str {
    let payload = match v {
        .Cancellation(x) => encode_OrderNotice(x),
        .Fill(x) => encode_OrderNotice(x),
        .Registration(x) => encode_MarketNotice(x),
        .Resolution(x) => encode_MarketNotice(x),
        .Reward(x) => encode_Payout(x),
        .Reply(x) => encode_Comment(x),
        .Yield(x) => encode_Payout(x),
        .FailedFill(x) => encode_OrderNotice(x),
        .Redemption(x) => encode_Redemption(x),
        .ComboRedemption(x) => encode_ComboRedemption(x),
        .Upgrade(x) => encode_TierUpgrade(x),
    }
    "{\"kind\":${v.kind()},\"payload\":$payload}"
}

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
            .OpenOrder(x) => encode_OpenOrder(x),
            .WalletOrder(x) => encode_WalletOrder(x),
            .AccountTrade(x) => encode_AccountTrade(x),
            .Notification(x) => encode_Notification(x),
            _ => fail polymarket.Error.Schema("unexpected account sample"),
        }
        std.sys.Stdio.write_out("{\"operation\":\"$op\",\"value\":$item}\n")?
    }
}
'''
