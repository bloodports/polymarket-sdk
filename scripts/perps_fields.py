"""Model projections for perpetual futures. Uses only public Blood fields."""
PUBLIC = ("Instrument", "PerpsFees", "PerpsBook", "PerpsTicker", "PerpsBuilder",
          "Candle", "FundingRate", "PerpsTrade", "PositionSnapshots", "PositionSnapshot")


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
'''
