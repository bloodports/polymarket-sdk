// Resume through public PerpsSession page cursors. No external transport.
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import assert from "node:assert/strict"
import { checkpoint } from "./cursor_bridge.mjs"

const fixtures = JSON.parse(readFileSync("fixtures/session_pages.json"))
const { PerpsSession } = await import(resolve(process.argv[2], ".compare/session_pages/session.js"))
const proxy = "0x" + "0".repeat(39) + "3"
const credentials = { proxy, secret: "stub only", privateKey: "unused", expiresAt: 4102444800000 }
const project = {
  listFills: f => f.tradeId,
  listNotifications: n => n.notification.id,
  listBuilderEarnings: e => e.earningId,
  listFundingPayments: p => p.id,
  listDeposits: d => d.amount,
  listWithdrawals: w => w.withdrawalId,
  listInternalTransfers: t => t.transferId,
  listEquityHistory: e => e.timestamp,
  listPnlHistory: p => p.timestamp,
}
function canonical(target) {
  const url = new URL(target, "https://fixture.invalid")
  url.searchParams.sort()
  return url.href
}

async function run({ operation: op, requests, params }) {
  let count = 0
  const fetch = async (input, init) => {
    const row = requests[count++]
    const req = new Request(input, init)
    assert.equal(req.method, row.body ? "POST" : "GET")
    assert.equal(canonical(req.url), canonical(row.target), op)
    if (row.body) assert.deepEqual(await req.json(), JSON.parse(row.body))
    assert.equal(req.headers.get("polymarket-proxy"), proxy)
    assert.equal(req.headers.get("polymarket-secret"), credentials.secret)
    return Response.json(row.response)
  }
  const session = new PerpsSession({ chainId: 137, onClose: () => {}, credentials, restUrl: "https://fixture.invalid", wsUrl: "wss://fixture.invalid", fetch })
  try {
    if (op === "markNotificationsRead") {
      await session.markNotificationsRead(params)
      return "ok"
    }
    const pages = []
    let query = session[op](params)
    for (;;) {
      const page = await query.firstPage()
      pages.push(page.items.map(project[op]).join(",") || "-")
      if (!page.hasMore) break
      const cursor = checkpoint(op, page.nextCursor)
      assert.ok(cursor && count < requests.length, op)
      if (op === "listBuilderEarnings") query = query.from(cursor)
      else query = session[op](op === "listFills" ? { ...params, cursor } : { cursor })
    }
    return pages.join("|")
  } catch (e) {
    if (e.name === "UnexpectedResponseError") return "pagination"
    if (e.name === "UserInputError" && !count) return "invalid"
    throw e
  } finally {
    await session.close()
    assert.equal(count, requests.length, op)
  }
}
for (const row of fixtures) console.log(row.operation, await run(row))
