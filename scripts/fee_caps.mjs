// Public arithmetic only. Both metadata reads are local, with no signer or network.
import assert from "node:assert/strict"
import {readFileSync} from "node:fs"
import {resolve} from "node:path"

const {resolveProtectedMarketOrderAmounts} = await import(resolve(process.argv[2], ".compare/order-grid/market.js"))
const cases = JSON.parse(readFileSync("fixtures/fee_caps.json", "utf8"))
async function amounts(row) {
  const market = async () => ({
    tickSize: Number(row.tick),
    feeInfo: {rate: Number(row.rate), exponent: Number(row.exponent)},
  })
  try {
    const {amounts} = await resolveProtectedMarketOrderAmounts(
      {side: "BUY", maxPrice: Number(row.price), amount: Number(row.amount), maxSpend: Number(row.max_spend)},
      {resolveMarket: market, fetchCurrentMarket: market, resolveBuilderTakerFeeRate: async () => Number(row.builder)},
    )
    return [String(amounts.offeredAmount), String(amounts.requestedAmount)]
  } catch (error) {
    if (error.message.startsWith("Cannot preserve maxPrice")) return "protection"
    if (error.message.startsWith("Protected BUY amount rounds to zero")) return "zero"
    throw error
  }
}

for (const [index, row] of cases.entries()) {
  const actual = await amounts(row)
  assert.deepEqual(actual, row.ts ?? row.exact, "fee cap " + (index + 1))
  if (row.ts) assert.notDeepEqual(row.ts, row.exact)
}
console.log(cases.length, "capped buys verified against TypeScript,", cases.filter(r => r.ts).length, "differences")
