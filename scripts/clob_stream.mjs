// Compare the binding schema, the market matcher and the physical subscription protocol.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const { MarketEventSchema } = await import(resolve(process.argv[2], "packages/bindings/dist/subscriptions/index.js"))
const { marketMatcherFor, syncMarketSubscription } = await import(resolve(process.argv[2], ".compare/clob_stream/protocol.js"))
const fixtures = JSON.parse(readFileSync("fixtures/clob_stream.json"))
const matches = [false, true].map(customFeatureEnabled => marketMatcherFor({ assetIds: ["1"], customFeatureEnabled }))
const sequence = s => s ? [s.epoch, s.value].join("/") : "-"
const project = {
  book: p => [p.assetId, p.bids[0].price, p.bids[0].size, sequence(p.sequence), p.hash ?? "-", p.tickSize],
  price_change: p => {
    const c = p.priceChanges.at(-1)
    return [c.assetId, c.side, c.price, c.size, sequence(c.sequence)]
  },
  last_trade_price: p => [p.assetId, p.side, p.price, p.size ?? "-", p.feeRateBps, p.transactionHash],
  tick_size_change: p => [p.assetId, p.oldTickSize, p.newTickSize],
  best_bid_ask: p => [p.assetId, p.bestBid, p.bestAsk, p.spread],
  new_market: p => [p.id, p.assetIds[1], p.eventMessage.id, p.line, p.feesEnabled],
  market_resolved: p => [p.id, p.winningAssetId, p.winningOutcome, p.tags[0]],
}

function check(row) {
  if (row.before) {
    const sent = []
    syncMarketSubscription(frame => sent.push(frame), row.before, row.after)
    return JSON.stringify(sent)
  }
  const parsed = MarketEventSchema.safeParse(row.frame)
  if (!parsed.success) return "dropped"
  const { type, payload } = parsed.data
  const source = type === "new_market" ? row.frame.condition_id : row.frame.market
  assert.equal(payload.conditionId ?? null, source ?? null)
  if (row.frame.timestamp == null) assert.equal(payload.timestamp ?? null, null)
  else assert.equal(BigInt(payload.timestamp), BigInt(row.frame.timestamp))
  return [type, ...project[type](payload), ...matches.map(f => f(parsed.data))].join(" ")
}
for (const row of fixtures) {
  const actual = check(row)
  assert.equal(actual, row.expected)
  console.log(row.operation, actual)
}
