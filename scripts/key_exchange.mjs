// Standalone L1 methods take an existing signature, never an account key.
import assert from "node:assert/strict"
import { resolve } from "node:path"
import { readFileSync } from "node:fs"
const load = name => import(resolve(process.argv[2], ".compare/standalone", name + ".js"))
const { createPublicClient } = await load("index")
const actions = await load("actions/index")
globalThis.fetch = () => { throw Error("offline") }
const proof = {
  address: "0x" + "0".repeat(39) + "1", nonce: 9,
  signature: "0x" + "ab".repeat(64) + "1b", timestamp: 1700000000,
}
for (const row of JSON.parse(readFileSync("fixtures/key_exchange.json"))) {
  const script = row.requests.slice()
  const client = createPublicClient({ fetch: async input => {
    const req = new Request(input)
    const { method, path, status, body } = script.shift()
    assert.equal(req.method, method)
    assert.equal(req.url, "https://clob.polymarket.com" + path)
    for (const [k,v] of Object.entries(proof)) assert.equal(req.headers.get("poly_" + k), String(v))
    assert.equal(req.headers.get("poly_api_key"), null)
    return Response.json(body, { status })
  } })
  let result
  try {
    const v = await actions[row.operation](client, proof)
    assert.ok(v.key === "fixture" && v.secret === "dGVzdC1zZWNyZXQ=" && v.passphrase === "mock")
    result = "proof"
  } catch (e) {
    if (e.name === "RequestRejectedError") result = "api " + e.status
    else if (e.name === "UnexpectedResponseError") result = "schema"
    else throw e
  }
  assert.equal(result, row.expected)
  assert.equal(script.length, 0)
  console.log(row.operation, row.requests.length, result)
}
