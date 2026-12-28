// Compare Data v2 requests and portable projections without using network I/O.
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import assert from "node:assert/strict"

const fixtures = JSON.parse(readFileSync("fixtures/data.json"))
const project = {
  listTrades: t => [t.assetId, t.side, t.size, t.price, t.timestamp / 1000],
  listActivity: a => [a.type, a.side, a.shares, a.amount, a.price, a.assetId],
  listPositions: p => [p.assetId, p.totalPnl, p.entryFeesUsdc, p.metadata.instrument.index, p.oppositeAssetId],
  fetchPortfolioValue: v => [v.wallet, v.value],
  fetchUserPnl: p => [p.interval, p.fidelity, p.sourceFidelity, p.points[0].realizedPnl,
    p.points[0].makerRebate, p.points[0].tradeCount],
  fetchUserVolume: v => [v.volume, v.volumeUsdc, v.tradeCount],
  fetchUserStats: u => [u.tradedMarketCount, u.biggestWin, u.views, u.allTimePnl.realizedPnl],
  listMarketHolders: h => [h.assetId, h.holders[0].amount, h.holders[0].totalPnl],
  fetchOpenInterest: o => [o.conditionId, o.value],
  listPriceHistory: h => [h.timestamp / 1000, h.price, h.resolutionSeconds],
  fetchTokenReferences: r => [r.assetId, r.module, r.outcomeIndex, r.oppositeAssetId, r.eventId],
  fetchEventLiveVolume: v => [v.takerVolumeTotal, v.markets[0].takerVolume],
  fetchResolutions: r => [r.status, r.price ?? "-", r.proposedPrice, r.reproposedPrice ?? "-", r.logIndex, ...r.payouts.map(p => BigInt(p.split(".")[0]) * 1000000n + BigInt((p.split(".")[1] ?? "").padEnd(6, "0"))), r.lastUpdatedAt],
  listBuilderLeaderboard: b => [b.rank, b.builderName, b.volume, b.activeUsers, b.builderCode],
  fetchBuilderVolume: b => [b.bucketDate, b.builderName, b.volume, b.activeUsers],
  listTraderLeaderboard: t => [t.rank, t.userName, t.pnl, t.volume],
  fetchTraderLeaderboardStanding: s => [s.pnlRank, s.userName, s.pnl, s.volume],
  listBiggestWinners: w => [w.rank, w.kind, w.assetId, w.pnl, w.resolvedAt / 1000],
}
function canonical(url) {
  // Documented aliases, see the Data API v2 OpenAPI overview.
  for (const key of ["conditionId", "condition_id"]) {
    if (url.searchParams.has(key)) {
      url.searchParams.append("condition", url.searchParams.get(key))
      url.searchParams.delete(key)
    }
  }
  url.searchParams.sort()
  return url.href
}
for (const row of fixtures) {
  const { operation: op, module, paging } = row
  const actions = await import(resolve(process.argv[2], ".compare/data", module + ".js"))
  const invoke = async payload => {
    let count = 0
    const get = async (target, options) => {
      count++
      const url = new URL(target, "https://fixture.invalid")
      if (options.params) url.search = options.params.toString()
      assert.equal(canonical(url), canonical(new URL(row.target, url.origin)), op)
      return options.schema.parse(payload)
    }
    const value = actions[op]({ data: { get } }, row.params)
    const result = await (paging ? value.firstPage() : value)
    assert.equal(count, 1)
    if (paging) assert.ok(result.hasMore && result.nextCursor === "a+/=")
    return paging ? result.items : result
  }
  const value = await invoke(row.response)
  const item = Array.isArray(value) ? value[0] : value
  if (process.argv.includes("--fields")) {
    console.log(JSON.stringify({ operation: op, value: item }))
    continue
  }
  const fields = project[op](item)
  assert.equal(fields.join(" "), row.expected, op)
  const malformed = paging ? { ...row.response, pagination: { ...row.response.pagination, has_more: false } } : {}
  await assert.rejects(() => invoke(malformed), error => error.name === "ZodError")
  console.log(op, fields.join(" "))
}
