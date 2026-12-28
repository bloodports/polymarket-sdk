use polymarket_client_sdk_v2::clob::ws::WsMessage;
use std::fmt::Write;
use std::{env, fs, time::Instant};

fn decode(raw: &str, kind: &str, verify: bool) -> i64 {
    let frame: WsMessage = serde_json::from_str(raw).expect("invalid market message");
    let (timestamp, n) = match frame {
        WsMessage::BestBidAsk(p) if kind == "best_bid_ask" => {
            if verify {
                println!(
                    "{kind} {} {:#x} {} {} {} {}",
                    p.timestamp, p.market, p.asset_id, p.best_bid, p.best_ask, p.spread
                );
            }
            (p.timestamp, 1)
        }
        WsMessage::LastTradePrice(p) if kind == "last_trade_price" => {
            if verify {
                println!(
                    "{kind} {} {:#x} {} {} {} {} {}",
                    p.timestamp,
                    p.market,
                    p.asset_id,
                    p.price,
                    p.size.unwrap(),
                    p.side.unwrap(),
                    p.fee_rate_bps.unwrap()
                );
            }
            (p.timestamp, 1)
        }
        WsMessage::PriceChange(p) if kind == "price_change" => {
            if verify {
                let mut line = format!("{kind} {} {:#x}", p.timestamp, p.market);
                for r in &p.price_changes {
                    write!(
                        line,
                        " {} {} {} {} {} {}",
                        r.asset_id,
                        r.price,
                        r.size.unwrap(),
                        r.side,
                        r.best_bid.unwrap(),
                        r.best_ask.unwrap()
                    )
                    .unwrap();
                }
                println!("{line}");
            }
            (p.timestamp, p.price_changes.len())
        }
        WsMessage::Book(p) if kind == "book" => {
            if verify {
                let mut line = format!("{kind} {} {:#x} {}", p.timestamp, p.market, p.asset_id);
                for r in p.bids.iter().chain(&p.asks) {
                    write!(line, " {} {}", r.price, r.size).unwrap();
                }
                println!("{line}");
            }
            (p.timestamp, p.bids.len() + p.asks.len())
        }
        _ => panic!("unexpected message"),
    };
    timestamp % 1000 + n as i64
}

fn main() {
    let mode = env::args().nth(1).unwrap();
    if mode == "ready" {
        println!("ready-a");
        return;
    }
    assert!(mode == "verify" || mode == "run");
    for (kind, count) in [
        ("best_bid_ask", 1024),
        ("last_trade_price", 1024),
        ("price_change", 512),
        ("book", 32),
    ] {
        let data = fs::read_to_string(format!("{kind}.ndjson")).unwrap();
        let rows = data.lines().collect::<Vec<_>>();
        assert_eq!(rows.len(), 32);
        if mode == "verify" {
            for raw in rows {
                decode(raw, kind, true);
            }
            continue;
        }
        for trial in 0..33 {
            let start = Instant::now();
            let mut checksum = 0;
            for i in 0..count {
                checksum += decode(rows[i % 32], kind, false);
            }
            let elapsed = start.elapsed().as_nanos();
            if trial >= 8 {
                println!("{kind} {count} {checksum} {elapsed}");
            }
        }
    }
}
