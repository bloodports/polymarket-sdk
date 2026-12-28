"""Independent projections for the public variants of PerpsEvent."""

PAYLOADS = {
    "order": "PerpsOrder", "fill": "PerpsFill", "builderFill": "BuilderEarning",
    "portfolio": "PerpsPortfolio", "balance": "PerpsBalance", "deposit": "PerpsDeposit",
    "withdrawal": "PerpsWithdrawal", "funding": "FundingPayment", "notification": "PerpsNotification",
    "tpsl": "PerpsUpdate.Trigger",
}


def projection(kind, field, tools, aliases, models):
    if not field.startswith("payload."):
        if field in ("type", "reason"):
            return [field], "str"
        name = {"eventTimestamp": "event_ms", "timestamp": "timestamp_ms",
                "previousSequence": "previous"}.get(field, field)
        return ["info", name], "str" if field == "channel" else "u64"
    # Same TS name can refer to fields of different types on each variant.
    root = PAYLOADS.get(kind)
    if not root:
        return None
    source = field.removeprefix("payload.")
    first = source.split(".")[0]
    if root == "PerpsFill" and first == "clientOrderId":
        return ["payload", "client_id"], models[root]["client_id"]
    if root in ("BuilderEarning", "PerpsWithdrawal") and first == "id":
        return None  # The source calls these earningId and withdrawalId.
    if first not in aliases.get(root, {}) and tools["snake"](first) not in models[root]:
        return None
    path, typ = tools["resolve"](models, aliases, set(), root, source)
    dest = path.removeprefix(root + ".").split(".")
    if root == "PerpsNotification" and len(dest) > 2:
        dest.pop(1)  # Flattened tag, also checked via notice.kind().
    return ["payload", *dest], typ


def program():
    return r'''
priv fn event_data(v: polymarket.PerpsUpdate) -> str {
    match v {
        .Balance(x) => encode_PerpsBalance(x),
        .Portfolio(x) => encode_PerpsPortfolio(x),
        .Order(x) => encode_PerpsOrder(x),
        .Fills(x) => {
            let rows: Vec<str> = []
            for item in x { rows.push(encode_PerpsFill(item)) }
            "[${std.text.join(rows, ",")}]"
        },
        .BuilderFills(x) => {
            let rows: Vec<str> = []
            for item in x { rows.push(encode_BuilderEarning(item)) }
            "[${std.text.join(rows, ",")}]"
        },
        .Funding(x) => encode_FundingPayment(x),
        .Deposit(x) => encode_PerpsDeposit(x),
        .Withdrawal(x) => encode_PerpsWithdrawal(x),
        .Notification(x) => encode_PerpsNotification(x),
        .Trigger { order_id, status, reason } => {
            let why = match reason { .Some(s) => std.json.encode(s), .None => "null" }
            "{\"order_id\":$order_id,\"status\":${std.json.encode(status)},\"reason\":$why}"
        },
    }
}
priv fn event_item(e: polymarket.PerpsEvent) -> str {
    let kind = std.json.encode(e.event_type())
    let reason = match e.resync_reason() { .Some(s) => std.json.encode(s), .None => "null" }
    let payload = "null"
    let info = match e {
        .Update(meta, v) => {
            payload = event_data(v)
            encode_PerpsEventInfo(meta)
        },
        .ServerResync(meta) => encode_PerpsEventInfo(meta),
        .SequenceGap { channel, previous, current } => {
            "{\"channel\":${std.json.encode(channel)},\"previous\":$previous,\"sequence\":$current}"
        },
        .Reconnect | .BuilderFillsUnavailable => "null",
    }
    "{\"type\":$kind,\"reason\":$reason,\"info\":$info,\"payload\":$payload}"
}
priv fn event_samples() needs { std.sys.Fs, std.sys.Stdio } fails { std.sys.IoError, std.Malformed, polymarket.Error } {
    let doc = discover.replay.parse(std.sys.Fs.read_text("fixtures/session_events.json")?)?
    let rows = doc.root()
    let it = rows.elems()
    while it.next(rows) is .Some(row) {
        let op = discover.replay.read(row, "operation")?
        if row.get("failure").is_some() { continue }
        let .Some(event) = discover.session_events.sample(row)? else { continue }
        std.sys.Stdio.write_out("{\"operation\":\"$op\",\"value\":${event_item(event)}}\n")?
    }
}
'''
