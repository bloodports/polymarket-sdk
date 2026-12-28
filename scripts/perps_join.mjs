// Feed the unified action two independent snapshots, including duplicate IDs.
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import assert from "node:assert/strict"

const actions = await import(resolve(process.argv[2], ".compare/perps_info/perps.js"))
const cases = JSON.parse(readFileSync("fixtures/perps_join.json"))
for (const row of cases) {
  const calls = []
  async function get(path, options) {
    calls.push(path)
    assert.equal(options.params.toString(), "")
    return options.schema.parse(path.endsWith("tickers") ? row.tickers : row.stats)
  }
  const task = actions.fetchPerpsTickers({ perps: { get } })
  if (row.expected === null) {
    await assert.rejects(task, error => error.name === "ZodError")
  } else {
    const actual = (await task).map(t => [String(t.instrumentId), t.symbol, t.openPrice ?? null, t.volume24h ?? null])
    assert.deepEqual(actual, row.expected, row.name)
  }
  assert.deepEqual(calls.sort(), ["/v1/info/statistics", "/v1/info/tickers"])
}
console.log(cases.length, "TypeScript ticker joins")
