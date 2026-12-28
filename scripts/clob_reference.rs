// Optional integration test compiled in a disposable copy of the pinned Rust SDK.
use std::env;
use std::fmt::{Display, Write};
use std::fs;
use std::path::PathBuf;

use polymarket_client_sdk_v2::clob::{types::response::OrderBookSummaryResponse, ws::WsMessage};
use polymarket_client_sdk_v2::types::Decimal;
use serde_json::Value;

fn opt(x: Option<impl Display>) -> String {
    x.map_or_else(|| "-".to_owned(), |d| d.to_string())
}

fn levels(rows: impl Iterator<Item = (Decimal, Decimal)>) -> String {
    let mut result = String::new();
    for (price, size) in rows {
        write!(result, "{price}@{size},").unwrap();
    }
    format!("[{result}]")
}

fn book(raw: Value) -> String {
    let Ok(b) = serde_json::from_value::<OrderBookSummaryResponse>(raw) else {
        return "rejected".to_string();
    };
    format!(
        "http {:#x} {} {} {} {} {} {} {} {} {}",
        b.market, b.timestamp.timestamp_millis(), b.asset_id,
        levels(b.bids.iter().map(|x| (x.price, x.size))),
        levels(b.asks.iter().map(|x| (x.price, x.size))),
        b.min_order_size, b.tick_size.as_decimal(), b.neg_risk,
        opt(b.last_trade_price), opt(b.hash)
    )
}

fn frame(raw: Value) -> String {
    let Ok(event) = serde_json::from_value::<WsMessage>(raw) else {
        return "rejected".to_string();
    };
    assert!(event.is_market());
    match event {
        WsMessage::Book(b) => format!(
            "snapshot {:#x} {} {} {} {} {}", b.market, b.timestamp, b.asset_id,
            levels(b.bids.iter().map(|x| (x.price, x.size))),
            levels(b.asks.iter().map(|x| (x.price, x.size))), opt(b.hash)
        ),
        WsMessage::PriceChange(b) => {
            let mut out = format!("changes {:#x} {}", b.market, b.timestamp);
            for c in b.price_changes {
                write!(
                    out, " {} {} {} {} {} {} {}", c.asset_id, c.side, c.price,
                    opt(c.size), opt(c.best_bid), opt(c.best_ask), opt(c.hash)
                ).unwrap();
            }
            out
        }
        WsMessage::LastTradePrice(b) => format!(
            "trade {:#x} {} {} {} {} {} {}", b.market, b.timestamp, b.asset_id,
            opt(b.side), b.price, opt(b.size), opt(b.fee_rate_bps)
        ),
        WsMessage::TickSizeChange(b) => format!(
            "tick {:#x} {} {} {} {}", b.market, b.timestamp, b.asset_id,
            b.old_tick_size, b.new_tick_size
        ),
        WsMessage::BestBidAsk(b) => format!(
            "best {:#x} {} {} {} {} {}", b.market, b.timestamp, b.asset_id,
            b.best_bid, b.best_ask, b.spread
        ),
        WsMessage::NewMarket(b) => format!(
            "listed {:#x} {} {} {} {} {} {} {} {}", b.market, b.timestamp,
            b.id, b.slug, b.question, b.asset_ids[0], b.outcomes[0], b.asset_ids[1], b.outcomes[1]
        ),
        WsMessage::MarketResolved(b) => format!(
            "resolved {:#x} {} {} {} {} {} {}", b.market, b.timestamp, b.id,
            b.asset_ids[0], b.asset_ids[1], b.winning_asset_id, b.winning_outcome
        ),
        _ => panic!("unexpected message"),
    }
}

#[test]
fn replay() {
    let dir = PathBuf::from(env::var_os("BLOOD_FIXTURES").unwrap());
    let load = |name| -> Value {
        serde_json::from_slice(&fs::read(dir.join(name)).unwrap()).unwrap()
    };
    let stream = load("clob_stream.json");
    let mut transcript = String::new();
    for row in load("rust_clob.json").as_array().unwrap() {
        let line = if row["source"] == "book.json" {
            book(load("book.json"))
        } else if let Some(idx) = row["clob_stream_index"].as_u64() {
            frame(stream[idx as usize]["frame"].clone())
        } else if let Some(b) = row.get("book") {
            book(b.clone())
        } else {
            frame(row.get("frame").unwrap().clone())
        };
        writeln!(transcript, "{line}").unwrap();
    }
    fs::write(env::var_os("BLOOD_ORACLE_OUT").unwrap(), transcript).unwrap();
}
