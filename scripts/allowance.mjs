// The only I/O paths are the explicit fake fetch and an in-memory typed signer.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"

import { resolve } from "node:path"

const root = process.argv[2]
const load = name => import(resolve(root, ".compare/trading", name + ".js"))
const { createPublicClient } = await load("clients")
const { authenticateWith } = await load("workflow")
const address = "0x" + "0".repeat(39) + "1"
const creds = { key: "fixture", secret: "dGVzdC1zZWNyZXQ=", passphrase: "mock" }
const context = JSON.parse(readFileSync("fixtures/trading_context.json"))
Date.now = () => 1700000000000
globalThis.crypto.getRandomValues = bytes => { bytes.fill(0); bytes[bytes.length - 1] = 42; return bytes }
globalThis.fetch = () => { throw new Error("external fetch forbidden") }

const hash = "0x" + "aa".repeat(32)
class FailedReceipt extends Error {}
async function run(row) {
  const events = []
  let posts = 0, signs = 0
  const signer = {
    getAddress: async () => address,
    signTypedData: async t => {
      assert.equal(t.primaryType, "Order")
      assert.equal(++signs, 1)
      return "0x" + "ab".repeat(64) + "1b"
    },
    sendTransaction: async req => {
      assert.equal(req.chainId, 137)
      events.push(["send", req.to.toLowerCase(), req.data.toLowerCase(), String(req.value ?? 0n)].join("/"))
      return { transactionId: hash, transactionHash: hash, wait: async () => {
        events.push("wait")
        if (row.failReceipt) throw new FailedReceipt()
        return { transactionHash: hash }
      } }
    },
  }
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    const url = new URL(req.url)
    assert.equal(url.origin, "https://clob.polymarket.com")
    if (url.pathname === "/auth/api-keys") return Response.json({ apiKeys: [creds.key] })
    const fixture = (row.context ?? context).find(q => q.path === url.pathname + url.search)
    if (fixture && req.method === "GET") return Response.json(fixture.response)
    assert.equal(req.headers.get("poly_api_key"), creds.key)
    assert.ok(req.headers.get("poly_signature"))
    if (url.pathname === "/order") {
      assert.equal(req.method, "POST")
      assert.ok(++posts <= 2)
      events.push("post#" + req.headers.get("poly_signature"))
      const status = posts === 1 ? row.status ?? 400 : row.retryStatus ?? 200
      if (status !== 200) return Response.json({ error: row.message ?? "allowance is not enough" }, { status })
      return Response.json({ orderID: "o", success: true, status: "live", makingAmount: "", takingAmount: "", errorMsg: "" })
    }
    assert.equal(req.method, "GET")
    url.searchParams.sort()
    events.push(url.pathname + url.search)
    if (url.pathname === "/balance-allowance/update") return Response.json({}, { status: row.refresh ?? 200 })
    assert.equal(url.pathname, "/balance-allowance")
    return Response.json({ balance: "100000000", allowances: row.allowances ?? {} }, { status: row.balanceStatus ?? 200 })
  }
  const c = createPublicClient({ fetch })
  const s = await c.beginAuthentication({ wallet: address, credentials: creds }, signer).then(authenticateWith(signer))
  try {
    const result = await s[row.operation](row.params)
    assert.equal(result.ok, true)
    events.push(result.status)
  } catch (e) {
    if (e instanceof FailedReceipt) events.push("failed")
    else if (e.name === "RequestRejectedError") events.push("api" + e.status)
    else if (e.name === "UnexpectedResponseError") events.push("schema")
    else throw e
  } finally {
    await s.closeSubscriptions()
    assert.equal(signs, 1)
  }
  return events.join(" ")
}

for (const row of JSON.parse(readFileSync("fixtures/allowance.json"))) {
  console.log(row.operation, await run(row))
}
