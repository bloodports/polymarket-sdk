// Route every call through the unified client, including error translation.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const { createPublicClient } = await import(resolve(process.argv[2], ".compare/client_auth/clients.js"))
const cases = JSON.parse(readFileSync("fixtures/gamma.json")).cases
for (const row of JSON.parse(readFileSync("fixtures/community.json"))) {
  cases.push({ ...row, paging: row.page !== "single" })
}
globalThis.fetch = () => { throw new Error("external fetch forbidden") }

async function run({ operation: op, body, status = 200 }) {
  const { params, target, paging } = cases.find(x => x.operation === op)
  let calls = 0
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    const actual = new URL(req.url)
    const want = new URL(target, op === "listComboMarkets" ? "https://combos-rfq-api.polymarket.com" : "https://gamma-api.polymarket.com")
    actual.searchParams.sort()
    want.searchParams.sort()
    assert.equal(actual.href, want.href)
    assert.equal(req.method, "GET")
    assert.equal(++calls, 1)
    return Response.json(body, { status })
  }
  const client = createPublicClient({ fetch })
  try {
    const action = client[op](params)
    const v = await (paging ? action.firstPage() : action)
    if (v === null) return "absent"
    if (op === "fetchCommentsById") return "items " + v.length
    if (["listEvents", "listMarkets", "listComboMarkets", "listComments", "listCommentsByUserAddress"].includes(op)) return "items " + v.items.length + " " + v.hasMore
    if (op === "fetchEvent") return "markets " + v.markets.length
    if (op === "fetchMarket") return "market " + v.outcomes.yes.label + " " + (v.outcomes.no.tokenId ?? "-")
    return "accepted"
  } catch (e) {
    if (e.name === "RequestRejectedError") return "api " + e.status
    if (e.name === "UnexpectedResponseError") return "schema"
    throw e
  } finally {
    await client.closeSubscriptions()
    assert.equal(calls, 1)
  }
}

for (const row of JSON.parse(readFileSync("fixtures/gamma_failures.json"))) {
  console.log(row.operation, await run(row))
}
