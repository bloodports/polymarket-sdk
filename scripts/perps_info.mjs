// Public Perps APIs. Check all follow-up requests produced by official cursors.
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import assert from "node:assert/strict"
import { checkpoint } from "./cursor_bridge.mjs"

const fixtures = JSON.parse(readFileSync("fixtures/perps_info.json"))
const ticker = t => [t.symbol, t.markPrice, t.fundingRate, t.openPrice, t.volume24h]
const project = {
  fetchPerpsInstruments: ([i]) => [i.category, i.symbol, i.riskTiers[0].maxLeverage, i.uiLiveTime],
  fetchPerpsFees: ([f]) => [f.category, f.takerFeeRate, f.tiers[0].makerFeeRate],
  fetchPerpsTicker: ticker,
  fetchPerpsTickers: ([t]) => ticker(t),
  fetchPerpsBook: b => [b.sequence, b.bids[0].price, b.asks[0].quantity],
  listPerpsCandles: ([c]) => [c.timestamp, c.open, c.close, c.volume, c.trades],
  listPerpsFundingHistory: ([a, b]) => [a.timestamp, a.fundingRate, b.timestamp, b.fundingRate],
  listPerpsTrades: ([a, b]) => [a.tradeId, a.price, a.quantity, b.tradeId, b.timestamp],
  fetchPerpsBuilderStatus: b => [b.registered, b.enabled, b.admissionEnabled, b.maxFeeRate],
  fetchPerpsRegistration: value => [value],
  fetchPerpsPositionSnapshots: ({ history: [f] }) => [f.tradeId, f.snapshot.entryPrice, f.snapshot.pnl],
}

function canonical(target, params) {
  const url = new URL(target, "https://fixture.invalid")
  if (params) url.search = params.toString()
  url.searchParams.sort()
  return url.href
}
for (const { operation: op, module, requests, params, expected } of fixtures) {
  const actions = await import(resolve(process.argv[2], ".compare/perps_info", module + ".js"))
  const invoke = async malformed => {
    let count = 0
    const read = async (target, options) => {
      const row = requests[count++]
      assert.equal(canonical(target, options.params), canonical(row.target), op)
      assert.deepEqual(options.json, row.body && JSON.parse(row.body))
      return options.schema.parse(malformed ? {} : row.response)
    }
    const client = { perps: { get: read, postRead: read } }
    const action = actions[op]
    if (!op.startsWith("list")) {
      const result = await action(client, params)
      assert.equal(count, requests.length)
      return result
    }
    const output = []
    let query = params
    for (;;) {
      const page = await action(client, query).firstPage()
      output.push(...page.items)
      if (!page.hasMore) break
      assert.ok(page.nextCursor && count < requests.length, op)
      query = { cursor: checkpoint(op, page.nextCursor) }
    }
    assert.equal(count, requests.length)
    return output
  }
  const value = await invoke(false)
  if (process.argv.includes("--fields")) {
    if (!["fetchPerpsRegistration"].includes(op)) {
      console.log(JSON.stringify({ operation: op, value: Array.isArray(value) ? value[0] : value }))
    }
    continue
  }
  const fields = project[op](value)
  assert.equal(fields.join(" "), expected, op)
  await assert.rejects(() => invoke(true), error => error.name === "ZodError")
  console.log(op, fields.join(" "))
}
