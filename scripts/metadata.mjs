// Use public package exports. Exercise each standalone read, even the ones
// that the decorated client normally uses only to prepare orders.
import assert from "node:assert/strict"
import { resolve } from "node:path"
import { readFileSync } from "node:fs"
const load = name => import(resolve(process.argv[2], ".compare/standalone", name + ".js"))
const { createPublicClient } = await load("index")
const actions = await load("actions/index")
globalThis.fetch = () => { throw Error("offline") }
for (const row of JSON.parse(readFileSync("fixtures/metadata.json"))) {
  const calls = []
  const client = createPublicClient({ fetch: async input => {
    const req = new Request(input)
    calls.push(req.method + " " + req.url)
    return Response.json(row.body, { status: row.status })
  } })
  const field = { fetchMarketInfo: "conditionId", fetchBuilderFeeRates: "builderCode" }[row.operation] ?? "assetId"
  let out
  try {
    const reply = await actions[row.operation](client, { [field]: row.arg }, { retries: 0 })
    if (row.operation === "fetchMarketInfo") {
      assert.deepEqual(reply.tokens.map(t => [t.assetId, t.tokenId, t.outcome]), row.body.t.map(t => [t.t, t.t, t.o]))
      out = [reply.tickSize, reply.negRisk, reply.feeInfo.rate, reply.feeInfo.exponent, reply.tokens.map(t => t.assetId)].join(" ")
    } else if (row.operation === "fetchBuilderFeeRates") out = [reply.maker, reply.taker].join(" ")
    else out = String(reply)
  } catch (e) {
    if (e.name === "UnexpectedResponseError") out = "schema"
    else if (e.name === "RequestRejectedError") out = "rejected:" + e.status
    else if (e.name === "UserInputError") out = "input"
    else throw e
  }
  assert.deepEqual(calls, ["GET https://clob.polymarket.com" + row.route])
  assert.equal(out, row.out)
  console.log(row.operation, row.route, out)
}
