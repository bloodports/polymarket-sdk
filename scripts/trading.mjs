// The only I/O paths are the explicit fake fetch and an in-memory typed signer.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { createRequire } from "node:module"
import { resolve } from "node:path"

const root = process.argv[2]
const load = name => import(resolve(root, ".compare/trading", name + ".js"))
const direct = process.argv[3] === "--standalone"
const { createPublicClient } = await load(direct ? "../standalone/index" : "clients")
const actions = direct ? await load("../standalone/actions/index") : null
const { authenticateWith, completeWith } = await load("workflow")
const { fetchBuilderFeeRates } = await load("actions/clob")
const require = createRequire(resolve(root, "packages/client/package.json"))
const TypedData = require("ox/TypedData")
const address = "0x" + "0".repeat(39) + "1"
const creds = { key: "fixture", secret: "dGVzdC1zZWNyZXQ=", passphrase: "mock" }
const context = JSON.parse(readFileSync("fixtures/trading_context.json"))
Date.now = () => 1700000000000
globalThis.crypto.getRandomValues = bytes => { bytes.fill(0); bytes[bytes.length - 1] = 42; return bytes }
globalThis.fetch = () => { throw new Error("external fetch forbidden") }

function project(value) {
  return JSON.stringify(Object.fromEntries(Object.keys(value).sort().map(key => [key, value[key]])))
}

async function run(row, action) {
  const reads = [], writes = [], signatures = []
  const op = row.operation
  const fixtures = row.context ?? context
  const finish = result => row.reads ? result : [fixtures.map(q => reads.filter(p => p === q.path).length).join(","), result].join(" ")
  const signer = {
    getAddress: async () => address,
    signTypedData: async t => {
      assert.equal(t.domain.chainId, 137)
      assert.equal(t.primaryType, "Order")
      signatures.push(TypedData.getSignPayload(t))
      return "0x" + "ab".repeat(64) + "1b"
    },
  }
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    const url = new URL(req.url)
    assert.equal(url.origin, "https://clob.polymarket.com")
    const path = url.pathname + url.search
    if (path === "/auth/api-keys") return Response.json({ apiKeys: [creds.key] })
    if (req.method === "GET") {
      const fixture = fixtures.find(item => item.path === path)
      assert.ok(fixture, "unexpected read " + path)
      reads.push(path)
      return Response.json(fixture.response, { status: fixture.status ?? 200 })
    }
    assert.equal(req.method, "POST")
    assert.equal(path, op === "postOrders" ? "/orders" : "/order")
    assert.equal(req.headers.get("poly_api_key"), creds.key)
    const auth = req.headers.get("poly_signature")
    assert.ok(auth)
    writes.push(auth)
    return Response.json(row.response, {
      status: row.status ?? 200,
      headers: row.header ? { "Retry-After": row.header } : {},
    })
  }
  const c = createPublicClient({ fetch })
  const s = await c.beginAuthentication({ wallet: address, credentials: creds }, signer).then(authenticateWith(signer))
  try {
    let v
    const input = row.params
    if (op === "get_builder_fee_rates") {
      const rates = await fetchBuilderFeeRates(s, input)
      return [rates.maker, rates.taker].join(" ")
    }
    if (action) {
      const flow = await actions[action](s, input)
      assert.equal(writes.length, 0)
      assert.equal(signatures.length, 0)
      v = await completeWith(signer)(flow)
    } else if (op === "postOrder" || op === "postOrders") {
      const signed = await s.createLimitOrder(input)
      v = op === "postOrder" ? await s.postOrder(signed) : await s.postOrders([signed, signed])
    } else if (op === "waitForOrderFillSettlement") {
      v = await s.waitForOrderFillSettlement(await s.placeMarketOrder(input))
    } else {
      v = await s[op](input)
    }
    assert.equal(signatures.length, 1)
    if (op.startsWith("create")) {
      return finish([signatures[0], project(v)].join(" "))
    }
    const result = op === "waitForOrderFillSettlement" ? v : (Array.isArray(v) ? v : [v]).map(project)
    return finish([...writes, ...result].join(" "))
  } catch (e) {
    if (!row.failure && row.reads) throw e
    let reason
    if (e.name === "InsufficientLiquidityError") reason = "depth"
    else if (e.name === "UserInputError") reason = "input"
    else if (e instanceof TypeError && e.message.startsWith("Expected a 32-byte hex string,")) reason = "input"
    else if (e.name === "TransactionFailedError") reason = "failed"
    else if (e.name === "UnexpectedResponseError") reason = "schema"
    else if (e.name === "RequestRejectedError") {
      reason = [e.status, e.restriction ?? "unknown", e.retryAfter ?? "-"].join(" ")
    } else throw e
    assert.equal(signatures.length, writes.length)
    return finish([...writes, reason].join(" "))
  } finally {
    await s.closeSubscriptions()
    if (row.reads) assert.deepEqual(reads.sort(), row.reads.slice().sort(), op)
    assert.equal(writes.length, row.response ? 1 : 0, op)
  }
}
const rows = JSON.parse(readFileSync("fixtures/trading.json"))
if (direct) {
  const oracle = readFileSync("fixtures/trading-ts.txt", "utf8").trimEnd().split("\n")
  for (const item of JSON.parse(readFileSync("fixtures/order_preparation.json"))) {
    const row = rows[item.row - 1]
    const posting = item.operation.endsWith("Posting")
    const expected = item.operation.replace(/^prepare/, posting ? "place" : "create").replace(/Posting$/, "")
    assert.equal(row.operation, expected)
    const result = await run(row, item.operation)
    assert.equal(expected + " " + result, oracle[item.row - 1])
    console.log(item.operation, item.row, result)
  }
} else {
  for (const row of rows) console.log(row.operation, await run(row))
}
