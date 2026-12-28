// Use the full REST response schema, including the seven-element candle tuples.
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import assert from "node:assert/strict"

const binding = await import(resolve(process.argv[2], "packages/bindings/dist/perps/index.js"))
function decode(body) {
  const result = binding.FetchPerpsStatisticsResponseSchema.safeParse(body)
  if (!result.success) return null
  return result.data.map(r => [String(r.instrumentId), r.symbol ?? null, r.volume, r.openPrice,
    r.klines.map(c => [String(c.timestamp), c.open, c.high, c.low, c.close, c.volume, String(c.trades)])])
}

const cases = JSON.parse(readFileSync("fixtures/perps_statistics.json"))
for (const row of cases) assert.deepEqual(decode(row.body), row.ts, row.name)
console.log(cases.length, "TypeScript statistics responses")
