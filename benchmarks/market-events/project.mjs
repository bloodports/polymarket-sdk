import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import { pathToFileURL } from "node:url"

const { MarketEventSchema } = await import(pathToFileURL(resolve(process.argv[2], "packages/bindings/dist/subscriptions/index.js")))
const pair = s => s ? [s.epoch, s.value] : [null, null]
const levels = xs => [xs.length, ...xs.flatMap(x => [x.price, x.size])]
const fields = {
  book: p => [p.assetId, ...pair(p.sequence), p.hash, p.tickSize, p.minOrderSize, p.lastTradePrice, p.negRisk,
    ...levels(p.bids), ...levels(p.asks)],
  price_change: p => p.priceChanges.flatMap(x => [x.assetId, x.side, x.price, x.size,
    ...pair(x.sequence), x.hash, x.bestBid, x.bestAsk]),
  best_bid_ask: p => [p.assetId, p.bestBid, p.bestAsk, p.spread],
  last_trade_price: p => [p.assetId, p.side, p.price, p.size, p.feeRateBps, p.transactionHash],
  new_market: p => [p.id, p.question, p.slug, p.assetIds.length, ...p.assetIds, ...p.outcomes],
  tick_size_change: p => [p.assetId, p.oldTickSize, p.newTickSize],
  market_resolved: p => [p.id, p.winningAssetId, p.winningOutcome],
}
const input = readFileSync("frames.ndjson", "utf8").split("\n")
for (const [i, line] of input.entries()) {
  if (line === "PONG") continue
  for (const row of [JSON.parse(line)].flat()) {
    const result = MarketEventSchema.safeParse(row)
    if (!result.success) throw Error("TypeScript rejected frame " + i)
    const { type, payload: p } = result.data
    const projected = [i, type, p.market, p.conditionId, p.timestamp, ...fields[type](p)]
    console.log(JSON.stringify(projected.map(value => value == null ? null : String(value))))
  }
}
