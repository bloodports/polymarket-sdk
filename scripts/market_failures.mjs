// Route every call through the unified client, including error translation.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const { createPublicClient } = await import(resolve(process.argv[2], ".compare/client_auth/clients.js"))
const cases = JSON.parse(readFileSync("fixtures/data.json"))
for (const row of JSON.parse(readFileSync("fixtures/community.json"))) {
  if (row.api === "data") cases.push({ ...row, paging: true })
}
for (const row of JSON.parse(readFileSync("fixtures/wire.json"))) {
  const request = { tokenId: "7" }
  if (["fetchPrice", "fetchPrices"].includes(row.operation)) request.side = "BUY"
  cases.push({ ...row, params: row.body ? [request] : request })
}
cases.push({ operation: "estimateMarketPrice", api: "clob", target: "/book?token_id=7",
  params: { tokenId: "7", side: "BUY", amount: "1" } })

function normalize(url) {
  for (const key of ["conditionId", "condition_id"]) {
    if (url.searchParams.has(key)) {
      url.searchParams.append("condition", url.searchParams.get(key))
      url.searchParams.delete(key)
    }
  }
  url.searchParams.sort()
  return url.href
}
globalThis.fetch = () => { throw new Error("external fetch forbidden") }

async function run({ operation: op, body, status = 200 }) {
  const { params, target, paging, api, body: batch } = cases.find(x => x.operation === op)
  let calls = 0
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    const actual = new URL(req.url)
    const host = api === "clob" ? "https://clob.polymarket.com" : "https://data-api.polymarket.com"
    assert.equal(normalize(actual), normalize(new URL(target, host)), op)
    assert.equal(req.method, batch ? "POST" : "GET")
    if (batch) assert.deepEqual(await req.json(), batch)
    assert.equal(++calls, 1)
    return Response.json(body, { status })
  }
  const client = createPublicClient({ fetch })
  try {
    const action = client[op](params)
    await (paging ? action.firstPage() : action)
    return "accepted"
  } catch (e) {
    if (e.name === "RequestRejectedError") return "api " + e.status
    if (e.name === "UnexpectedResponseError") return "schema"
    if (e.name === "InsufficientLiquidityError") return "illiquid"
    if (e.name === "InvariantError") return "invariant"
    throw e
  } finally {
    await client.closeSubscriptions()
    assert.equal(calls, 1)
  }
}

for (const row of JSON.parse(readFileSync("fixtures/market_failures.json"))) {
  console.log(row.operation, await run(row))
}
