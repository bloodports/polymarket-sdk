// Run public action exports offline. Even the authenticated deployment
// returns a fake handle and never starts a poll.
import assert from "node:assert/strict"
import { resolve } from "node:path"
import { readFileSync } from "node:fs"
const load = name => import(resolve(process.argv[2], ".compare/standalone", name + ".js"))
const { createPublicClient, createSecureClient, relayerApiKey } = await load("index")
const actions = await load("actions/index")
const address = "0x" + "0".repeat(39) + "1"
const apiKey = relayerApiKey({ address, key: "local" })
const credentials = { key: "fixture", secret: "dGVzdC1zZWNyZXQ=", passphrase: "mock" }
const signer = { getAddress: async () => address }
const wallets = ["EOA", "POLY_PROXY", "GNOSIS_SAFE", "DEPOSIT_WALLET"]
globalThis.fetch = () => { throw Error("offline") }
Date.now = () => 1700000000000
for (const row of JSON.parse(readFileSync("fixtures/relay_inspection.json"))) {
  const calls = []
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    if (req.url === "https://clob.polymarket.com/auth/api-keys" && row.wire) {
      assert.equal(req.headers.get("relayer_api_key"), null)
      return Response.json({ apiKeys: [credentials.key] })
    }
    assert.equal(req.headers.get("relayer_api_key"), "local")
    assert.equal(req.headers.get("relayer_api_key_address"), address)
    assert.equal(req.headers.get("poly_api_key"), null)
    if (row.wire) assert.deepEqual(await req.json(), row.wire)
    calls.push(req.method + " " + req.url)
    return Response.json(row.body, { status: row.status })
  }
  const client = row.wire
    ? await createSecureClient({ fetch, apiKey, wallet: address, signer, credentials })
    : createPublicClient({ fetch, apiKey })
  let out
  try {
    switch (row.operation) {
      case "fetchExecuteParams": {
        const p = await actions.fetchExecuteParams(client, { address, type: row.arg })
        out = p.address + " " + p.nonce
        break
      }
      case "isWalletDeployed":
        out = String(await actions.isWalletDeployed(client, { wallet: address, type: wallets.indexOf(row.arg) }))
        break
      case "fetchTransaction": {
        const t = await actions.fetchTransaction(client, { transactionId: row.arg })
        out = [t.transactionId, t.state, t.transactionHash ?? "-", t.errorMsg ?? "-"].join(" ")
        break
      }
      case "deployDepositWallet": {
        const h = await actions.deployDepositWallet(client)
        out = [h.transactionId, h.transactionHash ?? "-"].join(" ")
        break
      }
      default: throw Error("unknown relayer operation")
    }
  } catch (e) {
    if (e.name === "UnexpectedResponseError") out = "schema"
    else if (e.name === "RequestRejectedError") out = "rejected:" + e.status
    else throw e
  } finally { await client.closeSubscriptions() }
  assert.deepEqual(calls, row.route === "-" ? [] : [(row.wire ? "POST " : "GET ") + "https://relayer-v2.polymarket.com" + row.route])
  assert.equal(out, row.out)
  console.log(row.operation, row.arg, row.route, out)
}
