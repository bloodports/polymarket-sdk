// Compare the standalone signed GETs on either side of an explicit refresh.
import assert from "node:assert/strict"
import { resolve } from "node:path"
import { readFileSync } from "node:fs"
const load = name => import(resolve(process.argv[2], ".compare/standalone", name + ".js"))
const { createSecureClient, relayerApiKey } = await load("index")
const actions = await load("actions/index")
const address = "0x" + "0".repeat(39) + "1"
const apiKey = relayerApiKey({ address, key: "local" })
const credentials = { key: "fixture", secret: "dGVzdC1zZWNyZXQ=", passphrase: "mock" }
const signer = { getAddress: async () => address }
globalThis.fetch = () => { throw Error("offline") }
Date.now = () => 1700000000000
for (const row of JSON.parse(readFileSync("fixtures/balance_refresh.json"))) {
  const calls = []
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    const url = new URL(req.url)
    if (url.origin === "https://relayer-v2.polymarket.com" && url.pathname === "/deployed") {
      assert.equal(url.searchParams.get("address").toLowerCase(), row.wallet)
      assert.equal(req.headers.get("poly_api_key"), null)
      return Response.json({ deployed: true })
    }
    assert.equal(url.origin, "https://clob.polymarket.com")
    assert.equal(req.headers.get("poly_api_key"), credentials.key)
    assert.equal(req.headers.get("relayer_api_key"), null)
    if (url.pathname === "/auth/api-keys") return Response.json({ apiKeys: [credentials.key] })
    assert.equal(req.method, "GET")
    assert.equal(req.headers.get("poly_timestamp"), "1700000000")
    assert.equal(req.headers.get("poly_address"), address)
    url.searchParams.sort()
    calls.push(url.pathname + url.search + "#" + req.headers.get("poly_signature"))
    if (url.pathname.endsWith("/update")) return new Response("", { status: row.refresh })
    return Response.json(row.body, { status: row.read })
  }
  const client = await createSecureClient({ fetch, apiKey, wallet: row.wallet, signer, credentials })
  let out
  try {
    assert.equal(client.account.walletType, row.kind)
    const b = await actions[row.operation](client, row.params)
    out = [b.balance, ...Object.entries(b.allowances).map(([k, v]) => k.toLowerCase() + "=" + v)].join(" ")
  } catch (e) {
    if (e.name === "UnexpectedResponseError") out = "schema"
    else if (e.name === "RequestRejectedError") out = "rejected:" + e.status
    else throw e
  } finally { await client.closeSubscriptions() }
  assert.equal(out, row.out)
  assert.equal(calls.length, row.operation === "updateBalanceAllowance" && row.refresh === 200 ? 2 : 1)
  console.log(row.operation, ...calls, out)
}
