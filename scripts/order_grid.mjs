// Exhaust every positive price on each supported grid with two size profiles.
// Only arithmetic runs. No wallet, signer, HTTP client or order post.
import { resolve } from "node:path"
import assert from "node:assert/strict"

const root = resolve(process.argv[2], ".compare/order-grid")
const { computeLimitOrderAmounts, computeMarketOrderAmounts } = await import(resolve(root, "amounts.js"))
const { validatePriceOnTickGrid } = await import(resolve(root, "context.js"))
const { resolveProtectedMarketOrderAmounts } = await import(resolve(root, "market.js"))

for (const step of [100000, 10000, 5000, 2500, 1000, 100]) {
  const tickSize = step / 1e6
  const market = async () => ({ tickSize })
  for (let i = 1; i * step < 1e6; i++) {
    const p = i * step
    const maxPrice = p / 1e6
    const price = validatePriceOnTickGrid(maxPrice, tickSize)
    for (const units of [19999, (1 + (i * 7919) % 100000) * 10000 + (i * 47) % 10000]) {
      const amount = units / 1e6
      const data = [step, p, units]
      for (const side of ["BUY", "SELL"]) {
        const { offeredAmount, requestedAmount } = computeLimitOrderAmounts({ tickSize, price, side, size: amount })
        data.push(offeredAmount, requestedAmount)
      }
      const buy = computeMarketOrderAmounts({ tickSize, price, side: "BUY", amount })
      const sell = computeMarketOrderAmounts({ tickSize, price, side: "SELL", amount })
      data.push(buy.offeredAmount, buy.requestedAmount, sell.offeredAmount, sell.requestedAmount)
      try {
        const protectedBuy = await resolveProtectedMarketOrderAmounts(
          { side: "BUY", amount, maxPrice }, { resolveMarket: market, fetchCurrentMarket: market })
        assert.deepEqual(protectedBuy.amounts, buy)
        data.push(1)
      } catch (error) {
        assert.match(error.message, /^Cannot preserve maxPrice/)
        data.push(0)
      }
      console.log(data.join(" "))
    }
  }
}
