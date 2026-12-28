// Read the SDK's concrete public event structures. Capture event_type as
// well so even the kind selected by this homogeneous batch is verified.
package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"strconv"
	"time"

	"github.com/GoPolymarket/polymarket-go-sdk/v2/pkg/clob/ws"
)

type Header struct {
	Event string `json:"event_type"`
}

func decode(raw []byte, kind string, verify bool) int64 {
	var event, timestamp string
	count := 1
	switch kind {
	case "best_bid_ask":
		var x struct {
			Header
			ws.BestBidAskEvent
		}
		if err := json.Unmarshal(raw, &x); err != nil {
			panic(err)
		}
		event, timestamp = x.Event, x.Timestamp
		if verify {
			fmt.Println(event, timestamp, x.Market, x.AssetID, x.BestBid, x.BestAsk, x.Spread)
		}
	case "last_trade_price":
		var x struct {
			Header
			ws.LastTradePriceEvent
		}
		if err := json.Unmarshal(raw, &x); err != nil {
			panic(err)
		}
		event, timestamp = x.Event, x.Timestamp
		if verify {
			fmt.Println(event, timestamp, x.Market, x.AssetID, x.Price, x.Size, x.Side, x.FeeRateBps)
		}
	case "price_change":
		var x struct {
			Header
			ws.PriceEvent
		}
		if err := json.Unmarshal(raw, &x); err != nil {
			panic(err)
		}
		event, timestamp = x.Event, x.Timestamp
		count = len(x.PriceChanges)
		if verify {
			out := []any{event, timestamp, x.Market}
			for _, r := range x.PriceChanges {
				out = append(out, r.AssetID, r.Price, r.Size, r.Side, r.BestBid, r.BestAsk)
			}
			fmt.Println(out...)
		}
	case "book":
		var x struct {
			Header
			ws.OrderbookEvent
		}
		if err := json.Unmarshal(raw, &x); err != nil {
			panic(err)
		}
		event, timestamp = x.Event, x.Timestamp
		count = len(x.Bids) + len(x.Asks)
		if verify {
			out := []any{event, timestamp, x.Market, x.AssetID}
			for _, row := range x.Bids {
				out = append(out, row.Price, row.Size)
			}
			for _, row := range x.Asks {
				out = append(out, row.Price, row.Size)
			}
			fmt.Println(out...)
		}
	default:
		panic("case")
	}
	stamp, err := strconv.ParseInt(timestamp, 10, 64)
	if err != nil || event != kind {
		panic("unexpected message")
	}
	return stamp%1000 + int64(count)
}

func main() {
	command := os.Args[1]
	if command == "ready" {
		fmt.Println("ready-a")
		return
	}
	if command != "verify" && command != "run" {
		panic("command")
	}
	for k, kind := range []string{"best_bid_ask", "last_trade_price", "price_change", "book"} {
		data, err := os.ReadFile(kind + ".ndjson")
		if err != nil {
			panic(err)
		}
		rows := bytes.Split(data, []byte("\n"))
		if len(rows) != 32 {
			panic("expected 32 frames")
		}
		if command == "verify" {
			for _, s := range rows {
				decode(s, kind, true)
			}
			continue
		}
		count := [...]int{1024, 1024, 512, 32}[k]
		for trial := 0; trial < 33; trial++ {
			start := time.Now()
			var checksum int64
			for i := 0; i < count; i++ {
				checksum += decode(rows[i%32], kind, false)
			}
			elapsed := time.Since(start).Nanoseconds()
			if trial >= 8 {
				fmt.Println(kind, count, checksum, elapsed)
			}
		}
	}
}
