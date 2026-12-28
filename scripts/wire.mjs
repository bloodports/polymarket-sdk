// Run the actual unified actions against a strict, in-memory HTTP service.
import assert from "node:assert/strict"
import {readFileSync} from "node:fs"
import {resolve} from "node:path"
const actions = await import(resolve(process.argv[2], ".compare/clob.js"))
const cases = JSON.parse(readFileSync("fixtures/wire.json"))
const book = b => [
  b.assetId, b.conditionId, b.timestamp, b.bids.at(-1).price, b.bids.at(-1).size,
  b.asks.at(-1).price, b.asks.at(-1).size, b.minOrderSize, b.tickSize, b.negRisk,
  b.lastTradePrice, b.hash ?? "-"
]
const project = {
  fetchMidpoint: x => [x], fetchSpread: x => [x], fetchPrice: x => [x],
  fetchMidpoints: x => ["7", x["7"]], fetchSpreads: x => ["7", x["7"]],
  fetchPrices: x => ["7", x["7"].BUY, x["7"].SELL ?? "-"],
  fetchOrderBook: book, fetchOrderBooks: x => book(x[0]),
  fetchLastTradePrice: x => x ? [x.side, x.price] : ["-"],
  fetchLastTradePrices: x => [x[0].assetId, x[0].side, x[0].price],
}
for (const row of cases) {
  const request = {assetId: "7"}
  if (["fetchPrice", "fetchPrices"].includes(row.operation)) request.side = "BUY"
  const input = row.body ? [request] : request
  const invoke = async response => {
    let count = 0
    const handle = (path, {params, json, schema}) => {
      count++
      const url = new URL(path, "https://fixture.invalid/")
      const expected = new URL(row.target, "https://fixture.invalid/")
      if (params !== undefined) url.search = params.toString()
      url.searchParams.sort()
      expected.searchParams.sort()
      assert.equal(url.href, expected.href)
      assert.deepEqual(json ?? null, row.body)
      return schema.parse(response)
    }
    const value = await actions[row.operation]({clob: {get: handle, postRead: handle}}, input)
    assert.equal(count, 1)
    return value
  }
  const value = await invoke(row.response)
  if (process.argv.includes("--fields")) {
    if (/^fetch(OrderBook|LastTradePrice)s?$/.test(row.operation)) {
      console.log(JSON.stringify({ operation: row.operation, value: Array.isArray(value) ? value[0] : value }))
    }
    continue
  }
  const result = project[row.operation](value).join(" ")
  assert.equal(result, row.expected, row.operation)
  await assert.rejects(invoke(row.invalid), e => e.name === "ZodError")
  console.log(row.operation, result)
}
