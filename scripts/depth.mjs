// Compare the public actions, including their input validation and page handling.
import assert from "node:assert/strict"
import {readFileSync} from "node:fs"
import {resolve} from "node:path"

const ref = p => import(resolve(process.argv[2], ".compare", p + ".js"))
const { estimateMarketPrice } = await ref("estimate")
const clob = await ref("clob")
const { entries, book, estimates } = JSON.parse(readFileSync("fixtures/depth.json"))
const project = {
  listCurrentRewards: r => [r.conditionId, r.sponsorsCount, r.totalDailyRate, r.rewardsConfig[0].ratePerDay],
  listMarketRewards: r => [r.conditionId, r.tokens[0].tokenId, r.tokens[0].price, r.rewardsConfig[0].ratePerDay],
  listRewardMarkets: r => [r.marketId, r.eventId, r.oneDayPriceChange, r.volume24hr, r.spread],
  fetchCurrentRebates: rs => rs.length ? [rs[0].makerAddress, rs[0].rebatedFeesUsdc] : ["empty"],
}
for (const {operation, params, response, target, expected} of entries) {
  const invoke = async payload => {
    let count = 0
    const get = async (path, opts) => {
      count++
      const url = new URL(path, "https://fixture.invalid")
      url.search = opts.params.toString()
      const wanted = new URL(target, url.origin)
      url.searchParams.sort()
      wanted.searchParams.sort()
      assert.equal(url.href, wanted.href, operation)
      return opts.schema.parse(payload)
    }
    const value = clob[operation]({ clob: { get } }, params)
    const page = operation.startsWith("list")
    const result = await (page ? value.firstPage() : value)
    assert.equal(count, 1)
    if (page) assert.ok(result.hasMore && result.nextCursor === "Yg==")
    return page ? result.items[0] : result
  }
  const value = await invoke(response)
  const fields = project[operation](value).join(" ")
  assert.equal(fields, expected)
  await assert.rejects(() => invoke(false), e => e.name === "ZodError")
  if (process.argv.includes("--fields")) {
    if (Array.isArray(value) && !value.length) continue
    console.log(JSON.stringify({ operation, value: Array.isArray(value) ? value[0] : value }))
  } else console.log(operation, fields)
}
for (const {side, quantity, orderType, expected, defaultOrderType, variant} of estimates) {
  let count = 0
  const get = async (path, opts) => {
    count++
    assert.equal(path + "?" + opts.params, "/book?token_id=7")
    const response = variant === "empty" ? {...book, bids: [], asks: []} : book
    return opts.schema.parse(response)
  }
  const params = { assetId: "7", side, [side === "BUY" ? "amount" : "shares"]: quantity }
  if (!defaultOrderType) params.orderType = orderType
  let result
  try {
    result = String(await estimateMarketPrice({ clob: { get } }, params))
  } catch (e) {
    if (e.name === "InsufficientLiquidityError") result = "illiquid"
    else if (e.name === "UserInputError") result = "invalid"
    else throw e
  }
  assert.equal(count, expected === "invalid" ? 0 : 1)
  // TypeScript converts the input to a binary float. Keep this disagreement visible.
  assert.equal(result, variant === "precision" ? "0.1" : expected)
  if (!process.argv.includes("--fields")) console.log("estimateMarketPrice", side, quantity, orderType, result)
}
