// TS remoteBuilderSigning, including exact JSON bytes and key isolation.
import assert from "node:assert/strict"
import { createHmac } from "node:crypto"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const load = name => import(resolve(process.argv[2], ".compare/session_keys", name + ".js"))
const { createSecureClient } = await load("clients")
const { remoteBuilderSigning } = await load("authorization")
const address = "0x" + "0".repeat(39) + "1"
const creds = { key: "fixture", secret: "dGVzdC1zZWNyZXQ=", passphrase: "mock" }
const url = "https://signer.invalid/api"
const apiKey = remoteBuilderSigning({ url, headers: () => ({ authorization: "Bearer mock" }) })
globalThis.fetch = () => { throw Error("external fetch forbidden") }
Date.now = () => 1700000000000

async function run(row) {
  let signed = 0, sent = 0, proof
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    const target = new URL(req.url)
    if (req.url === url) {
      assert.equal(req.headers.get("authorization"), "Bearer mock")
      assert.equal(req.headers.get("poly_api_key"), null)
      const msg = await req.json()
      const key = createHmac("sha256", "builder").update(
        "1700000000" + msg.method + msg.path + (msg.body ?? "")
      ).digest("base64").replaceAll("+", "-").replaceAll("/", "_")
      if (msg.path !== "/auth/api-keys") {
        assert.equal(++signed, 1)
        assert.deepEqual(msg, { path: row.signPath ?? row.target.split("?")[0], method: row.body ? "POST" : "GET",
          ...(row.body ? { body: row.body } : {}) })
        if (row.failure === "http") return Response.json({}, { status: 503 })
        if (row.failure === "schema") return Response.json({ POLY_BUILDER_SIGNATURE: key })
        proof = key
      }
      return Response.json({
        POLY_BUILDER_API_KEY: "demo", POLY_BUILDER_PASSPHRASE: "stub",
        POLY_BUILDER_TIMESTAMP: "1700000000", POLY_BUILDER_SIGNATURE: key,
      })
    }
    assert.equal(target.origin, "https://clob.polymarket.com")
    assert.equal(req.headers.get("authorization"), null)
    if (target.pathname === "/auth/api-keys") return Response.json({ apiKeys: [creds.key] })
    assert.equal(++sent, 1)
    assert.equal(target.pathname + target.search, row.target)
    assert.equal(await req.text(), row.body)
    assert.equal(req.headers.get("poly_builder_signature"), proof)
    assert.equal(req.headers.get("poly_api_key"), row.operation.endsWith("Scoring") ? "fixture" : null)
    return Response.json(row.response)
  }
  const signer = { getAddress: async () => address, signTypedData: async () => { throw Error("unexpected wallet access") } }
  const s = await createSecureClient({ signer, wallet: address, fetch, credentials: creds, apiKey })
  try {
    let v
    switch (row.operation) {
      case "fetchMidpoint": v = await s.fetchMidpoint({ assetId: "7" }, { retries: 0 }); break
      case "fetchMidpoints": v = (await s.fetchMidpoints([{ assetId: "7" }]))["7"]; break
      case "fetchPrices": v = (await s.fetchPrices([{ assetId: "7", side: "BUY" }]))["7"].BUY; break
      case "fetchSpreads": v = (await s.fetchSpreads([{ assetId: "7" }]))["7"]; break
      case "fetchLastTradePrices": v = (await s.fetchLastTradePrices([{ assetId: "7" }]))[0].price; break
      case "fetchOrderBooks": v = (await s.fetchOrderBooks([{ assetId: "7" }]))[0].assetId; break
      case "fetchOrderScoring": v = await s.fetchOrderScoring({ orderId: "a+b" }); break
      case "fetchOrdersScoring": v = (await s.fetchOrdersScoring({ orderIds: ['a"b', "c"] }, { retries: 0 }))['a"b']; break
      default: throw Error("unknown action")
    }
    assert.ok(!row.failure && signed === 1 && sent === 1)
    return [v, proof].join(" ")
  } catch (e) {
    if (!row.failure || (e.name !== "SigningError" && e.cause?.name !== "SigningError")) throw e
    assert.ok(signed === 1 && sent === 0)
    return "signing"
  } finally {
    await s.closeSubscriptions()
  }
}

for (const row of JSON.parse(readFileSync("fixtures/builder_auth.json"))) console.log(row.operation, await run(row))
