// Node executes the compiled TypeScript schema used by the unified client.
import {readFileSync} from "node:fs"
import {pathToFileURL} from "node:url"
import {hrtime} from "node:process"

const {MarketEventSchema} = await import(pathToFileURL(process.argv[2]))
const cases = {best_bid_ask: 1024, last_trade_price: 1024, price_change: 512, book: 32}
const command = process.argv[3]

function decode(raw, kind) {
  const event = MarketEventSchema.safeParse(JSON.parse(raw))
  if (!event.success) throw event.error
  if (event.data.type !== kind || event.data.payload.timestamp == null) throw Error("unexpected message")
  return event.data.payload
}

function verify(p, kind) {
  const out = [kind, p.timestamp, p.conditionId]
  if (kind === "price_change") {
    for (const c of p.priceChanges) out.push(c.assetId, c.price, c.size, c.side, c.bestBid, c.bestAsk)
  } else {
    out.push(p.assetId)
    if (kind === "book") {
      for (const row of [...p.bids, ...p.asks]) out.push(row.price, row.size)
    } else if (kind === "last_trade_price") out.push(p.price, p.size, p.side, p.feeRateBps)
    else out.push(p.bestBid, p.bestAsk, p.spread)
  }
  console.log(out.join(" "))
}

function sample(rows, kind, count) {
  let total = 0
  for (let i = 0; i < count; i++) {
    const p = decode(rows[i % 32], kind)
    const n = kind === "book" ? p.bids.length + p.asks.length : kind === "price_change" ? p.priceChanges.length : 1
    total += Number(p.timestamp) % 1000 + n
  }
  return total
}

if (command === "ready") console.log("ready-a")
else if (!["run", "verify"].includes(command)) throw Error("command")
else for (const [kind, count] of Object.entries(cases)) {
  const rows = readFileSync(kind + ".ndjson", "utf8").split("\n")
  if (rows.length !== 32) throw Error("expected 32 frames")
  if (command === "verify") {
    for (const row of rows) verify(decode(row, kind), kind)
    continue
  }
  for (let trial = 0; trial < 33; trial++) {
    const start = hrtime.bigint()
    const checksum = sample(rows, kind, count)
    const elapsed = hrtime.bigint() - start
    if (trial >= 8) console.log(kind, count, checksum, elapsed.toString())
  }
}
