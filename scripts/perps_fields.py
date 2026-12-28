"""Model projections for perpetual futures. Uses only public Blood fields."""
PUBLIC = ("Instrument", "PerpsFees", "PerpsBook", "PerpsTicker", "PerpsBuilder",
          "Candle", "FundingRate", "PerpsTrade", "PositionSnapshots", "PositionSnapshot")

PRIVATE = ("PerpsAccountConfig", "AutoCancelStatus", "PerpsBalance", "BuilderApproval",
           "BuilderEarningsSummary", "PerpsChase", "PerpsOrder", "PerpsPortfolio",
           "PositionSnapshots", "AccountStats", "PerpsTwap", "BuilderEarning",
           "PerpsDeposit", "PerformancePoint", "PerpsFill", "FundingPayment",
           "InternalTransfer", "NoticeEntry", "PerpsWithdrawal")


def program():
    return r'''
priv fn snapshot_status(s: polymarket.SnapshotStatus) -> str {
    let value = match s { .Available(x) => encode_PositionSnapshot(x), _ => "null" }
    "{\"label\":${std.json.encode(s.wire())},\"Available\":$value}"
}

priv fn perps_samples() needs { std.sys.Fs, std.sys.Stdio } fails { std.sys.IoError, std.Malformed, polymarket.Error } {
    let doc = discover.replay.parse(std.sys.Fs.read_text("fixtures/perps_info.json")?)?
    let rows = doc.root()
    let it = rows.elems()
    while it.next(rows) is .Some(row) {
        let op = discover.replay.read(row, "operation")?
        let item = match discover.perps_info.sample(row)? {
            .Instrument(x) => encode_Instrument(x),
            .PerpsFees(x) => encode_PerpsFees(x),
            .PerpsBook(x) => encode_PerpsBook(x),
            .PerpsTicker(x) => encode_PerpsTicker(x),
            .PerpsBuilder(x) => encode_PerpsBuilder(x),
            .PositionSnapshots(x) => encode_PositionSnapshots(x),
            .Candle(x) => encode_Candle(x),
            .Rates(x) => encode_FundingRate(x[0]),
            .Trades(x) => encode_PerpsTrade(x[0]),
            .Registered(_) => continue,
        }
        std.sys.Stdio.write_out("{\"operation\":\"$op\",\"value\":$item}\n")?
    }
}

priv fn perps_notice(v: polymarket.PerpsNotice) -> str {
    let items: Vec<str> = ["\"kind\":${std.json.encode(v.kind())}"]
    match v {
        .Changed { instrument_id, side, size, average, leverage, order_type, .. } => {
            items.push("\"instrument_id\":${std.json.encode(instrument_id)}")
            items.push("\"side\":${std.json.encode(side.wire())}")
            items.push("\"size\":${std.json.encode(size.text())}")
            items.push("\"average\":${std.json.encode(average.text())}")
            items.push("\"leverage\":${std.json.encode(leverage)}")
            if order_type is .Some(x) {
                items.push("\"order_type\":${std.json.encode(x)}")
            }
        },
        .Closed { instrument_id, side, size, average, pnl, order_type } => {
            items.push("\"instrument_id\":${std.json.encode(instrument_id)}")
            items.push("\"side\":${std.json.encode(side.wire())}")
            items.push("\"size\":${std.json.encode(size.text())}")
            items.push("\"average\":${std.json.encode(average.text())}")
            items.push("\"pnl\":${std.json.encode(pnl.text())}")
            if order_type is .Some(x) {
                items.push("\"order_type\":${std.json.encode(x)}")
            }
        },
        .Canceled { instrument_id, side, size, price } => {
            items.push("\"instrument_id\":${std.json.encode(instrument_id)}")
            items.push("\"side\":${std.json.encode(side.wire())}")
            items.push("\"size\":${std.json.encode(size.text())}")
            items.push("\"price\":${std.json.encode(price.text())}")
        },
        .IsolatedWarning { instrument_id, mark, liquidation_price } => {
            items.push("\"instrument_id\":${std.json.encode(instrument_id)}")
            items.push("\"mark\":${std.json.encode(mark.text())}")
            items.push("\"liquidation_price\":${std.json.encode(liquidation_price.text())}")
            items.push("\"margin\":${std.json.encode("isolated")}")
        },
        .CrossWarning { mark, affected } => {
            items.push("\"mark\":${std.json.encode(mark.text())}")
            items.push("\"affected\":${std.json.encode(affected)}")
            items.push("\"margin\":${std.json.encode("cross")}")
        },
        .Liquidated { instrument_id, side, closed, pnl, margin, backstop } => {
            items.push("\"instrument_id\":${std.json.encode(instrument_id)}")
            items.push("\"side\":${std.json.encode(side.wire())}")
            items.push("\"closed\":${std.json.encode(closed.text())}")
            if pnl is .Some(x) {
                items.push("\"pnl\":${std.json.encode(x.text())}")
            }
            items.push("\"margin\":${std.json.encode(margin)}")
            items.push("\"backstop\":${std.json.encode(backstop)}")
        },
        .Deleveraged { instrument_id, side, closed, price, pnl, margin } => {
            items.push("\"instrument_id\":${std.json.encode(instrument_id)}")
            items.push("\"side\":${std.json.encode(side.wire())}")
            items.push("\"closed\":${std.json.encode(closed.text())}")
            items.push("\"price\":${std.json.encode(price.text())}")
            items.push("\"pnl\":${std.json.encode(pnl.text())}")
            items.push("\"margin\":${std.json.encode(margin)}")
        },
    }
    "{${std.text.join(items, ",")}}"
}

priv fn session_samples() needs { std.sys.Fs, std.sys.Stdio } fails { std.sys.IoError, std.Malformed, polymarket.Error } {
    let doc = discover.replay.parse(std.sys.Fs.read_text("fixtures/session_reads.json")?)?
    let rows = doc.root()
    let it = rows.elems()
    while it.next(rows) is .Some(row) {
        let op = discover.replay.read(row, "operation")?
        let item = match discover.session_reads.sample(row)? {
            .PerpsAccountConfig(x) => encode_PerpsAccountConfig(x),
            .AutoCancelStatus(x) => encode_AutoCancelStatus(x),
            .PerpsBalance(x) => encode_PerpsBalance(x),
            .BuilderApproval(x) => encode_BuilderApproval(x),
            .BuilderEarningsSummary(x) => encode_BuilderEarningsSummary(x),
            .PerpsChase(x) => encode_PerpsChase(x),
            .PerpsOrder(x) => encode_PerpsOrder(x),
            .PerpsPortfolio(x) => encode_PerpsPortfolio(x),
            .PositionSnapshots(x) => encode_PositionSnapshots(x),
            .AccountStats(x) => encode_AccountStats(x),
            .PerpsTwap(x) => encode_PerpsTwap(x),
            .BuilderEarning(x) => encode_BuilderEarning(x),
            .PerpsDeposit(x) => encode_PerpsDeposit(x),
            .PerpsFill(x) => encode_PerpsFill(x),
            .FundingPayment(x) => encode_FundingPayment(x),
            .InternalTransfer(x) => encode_InternalTransfer(x),
            .PerpsWithdrawal(x) => encode_PerpsWithdrawal(x),
            .Performance(x) => encode_PerformancePoint(x[0]),
            .Notifications(entries) => {
                for entry in entries {
                    let encoded = encode_NoticeEntry(entry)
                    std.sys.Stdio.write_out("{\"operation\":\"$op\",\"value\":$encoded}\n")?
                }
                continue
            },
            .Unread(_) | .Marked => continue,
        }
        std.sys.Stdio.write_out("{\"operation\":\"$op\",\"value\":$item}\n")?
    }
}

priv fn risk_samples() needs { std.sys.Fs, std.sys.Stdio } fails { std.sys.IoError, std.Malformed, polymarket.Error } {
    let doc = discover.replay.parse(std.sys.Fs.read_text("fixtures/session_risk.json")?)?
    let rows = doc.root()
    let it = rows.elems()
    while it.next(rows) is .Some(row) {
        if row.get("compareFields").is_none() { continue }
        let op = discover.replay.read(row, "operation")?
        for v in discover.session_risk.sample(row)? {
            let item = match v {
                .Applied(x) => "\"instrument_id\":${x.instrument_id},\"value\":${x.value},\"cross\":${x.cross}",
                .Rejected { instrument_id, reason } => "\"instrument_id\":$instrument_id,\"reason\":${std.json.encode(reason)}",
            }
            std.sys.Stdio.write_out("{\"operation\":\"$op\",\"value\":{\"status\":\"${v.status()}\",$item}}\n")?
        }
    }
}

priv fn encode_ack(v: polymarket.OrderAck) -> str {
    let model = encode_OrderAck(v)
    "{\"status\":${std.json.encode(v.status())},${model[1..model.len()]}"
}
priv fn cancellation_samples() needs { std.sys.Fs, std.sys.Stdio } fails { std.sys.IoError, std.Malformed, polymarket.Error } {
    let doc = discover.replay.parse(std.sys.Fs.read_text("fixtures/session_cancel.json")?)?
    let rows = doc.root()
    let it = rows.elems()
    while it.next(rows) is .Some(row) {
        if row.get("compareFields").is_none() { continue }
        let op = discover.replay.read(row, "operation")?
        let hashes: Vec<str> = []
        let report = discover.session_cancel.sample(row, mut hashes)?
        for v in report.results {
            std.sys.Stdio.write_out("{\"operation\":\"$op\",\"value\":${encode_ack(v)}}\n")?
        }
    }
}

priv fn placement_samples() needs { std.sys.Fs, std.sys.Stdio } fails { std.sys.IoError, std.Malformed, polymarket.Error } {
    let doc = discover.replay.parse(std.sys.Fs.read_text("fixtures/session_orders.json")?)?
    let rows = doc.root()
    let it = rows.elems()
    while it.next(rows) is .Some(row) {
        if row.get("compareFields").is_none() { continue }
        let op = discover.replay.read(row, "operation")?
        let value = match discover.session_orders.sample(row)? {
            .Entry(x) => encode_PerpsPlacement(x),
            .Position(x) => encode_PlacedExits(x),
            .Batch(values) => {
                for v in values {
                    std.sys.Stdio.write_out("{\"operation\":\"$op\",\"value\":${encode_ack(v)}}\n")?
                }
                continue
            },
        }
        std.sys.Stdio.write_out("{\"operation\":\"$op\",\"value\":$value}\n")?
    }
}
'''
