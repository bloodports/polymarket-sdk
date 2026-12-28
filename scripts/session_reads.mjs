// Public PerpsSession methods. Underlying fetch is replaced in memory.
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import assert from "node:assert/strict"

const fixtures = JSON.parse(readFileSync("fixtures/session_reads.json"))
const { PerpsSession } = await import(resolve(process.argv[2], ".compare/session_reads/session.js"))
const proxy = "0x" + "0".repeat(39) + "3"
const credentials = { proxy, secret: "stub only", privateKey: "unused", expiresAt: 4102444800000 }
const order = ([o]) => [o.id, o.status, o.price, o.restingQuantity]
const project = {
  fetchBalances: ([b]) => [b.asset, b.balance, b.value],
  fetchPortfolio: p => [p.positions[0].size, p.positions[0].unrealizedPnl, p.margin.availableOrderMargin, p.withdrawable],
  fetchStats: x => [x.volume7d, x.takerVolume7d, x.entityId],
  fetchAccountConfig: ([c]) => [c.instrumentId, c.leverage, c.cross],
  fetchOpenOrders: order,
  fetchOrders: order,
  fetchAutoCancelStatus: s => [s.triggered, s.dailyLimit, s.nextReset],
  fetchTwaps: ([t]) => [t.twapId, t.quantity, t.intervalMs],
  fetchChases: ([c]) => [c.chaseId, c.quantity, c.reprices],
  fetchPositionSnapshots: ({ history: [f] }) => [f.tradeId, f.snapshot.pnlPercent, f.snapshot.leverage],
  listFills: ([f]) => [f.tradeId, f.totalFee, f.pnl],
  listNotifications: ([n]) => [n.notification.id, n.timestamp],
  fetchUnreadNotificationsCount: n => [n],
  markNotificationsRead: () => ["ok"],
  fetchBuilderApprovals: ([a]) => [a.maxFeeRate, a.approvalVersion],
  listBuilderEarnings: ([e]) => [e.earningId, e.totalFee, e.builderFee],
  fetchBuilderEarningsSummary: s => [s.assets[0].builderFee, s.traderCount, s.activeApprovalCount],
  listFundingPayments: ([p]) => [p.id, p.funding, p.timestamp],
  listDeposits: ([d]) => [d.amount, d.status],
  listWithdrawals: ([w]) => [w.withdrawalId, w.amount, w.fee, w.status],
  listInternalTransfers: ([t]) => [t.transferId, t.amount, t.direction],
  listEquityHistory: ([, e]) => [e.timestamp, e.equity],
  listPnlHistory: ([p]) => [p.timestamp, p.pnl],
}
function canonical(target) {
  const url = new URL(target, "https://fixture.invalid")
  url.searchParams.sort()
  return url.href
}
for (const { operation: op, requests, params, expected, failures } of fixtures) {
  const run = async fault => {
    let count = 0
    const fetch = async (input, init) => {
      const row = requests[count++]
      const req = new Request(input, init)
      assert.equal(req.method, row.body ? "POST" : "GET")
      assert.equal(canonical(req.url), canonical(row.target), op)
      if (row.body) assert.deepEqual(await req.json(), JSON.parse(row.body))
      assert.equal(req.headers.get("polymarket-proxy"), proxy)
      assert.equal(req.headers.get("polymarket-secret"), credentials.secret)
      if (count === requests.length) {
        if (fault === "schema") return Response.json({})
        if (fault === "api 422") return Response.json({ error: "invalid request" }, { status: 422 })
        if (fault === "rejected") return Response.json({ status: "err", error: "refused" })
      }
      return Response.json(row.response)
    }
    const session = new PerpsSession({ chainId: 137, onClose: () => {}, credentials, restUrl: "https://fixture.invalid", wsUrl: "wss://fixture.invalid", fetch })
    try {
      const value = session[op](params)
      const result = await (op.startsWith("list") ? value.firstPage() : value)
      assert.equal(count, requests.length)
      return op.startsWith("list") ? result.items : result
    } finally { await session.close() }
  }
  const value = await run()
  if (process.argv.includes("--fields")) {
    if (!["markNotificationsRead","fetchUnreadNotificationsCount"].includes(op)) {
      const selected = op === "listNotifications" ? value : [Array.isArray(value) ? value[0] : value]
      for (const model of selected) console.log(JSON.stringify({ operation: op, value: model },
        (_, value) => typeof value === "bigint" ? value.toString() : value))
    }
    continue
  }
  const fields = project[op](value)
  assert.equal(fields.join(" "), expected, op)
  for (const failure of failures) {
    await assert.rejects(() => run(failure), error => {
      if (failure === "schema") return error.name === "UnexpectedResponseError"
      if (failure === "api 422") return error.name === "RequestRejectedError" && error.status === 422
      return failure === "rejected" && error.name === "RequestRejectedError" && error.status === 200
    })
  }
  console.log(op, [fields.join(" "), ...failures].join(" | "))
}
