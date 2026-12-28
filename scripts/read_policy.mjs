// Public and authenticated per-call controls from client/src/ServiceClient.test.ts.
// The transport is synthetic. The retry policy and error translation are real.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const deposit = "0x94bf330955a0b957662feaf878de77bf25f76cd9"
const { relayerApiKey } = await import(resolve(process.argv[2], ".compare/session_keys/authorization.js"))
const { createPublicClient, createSecureClient } = await import(resolve(process.argv[2], ".compare/trading/clients.js"))
const { authenticateWith } = await import(resolve(process.argv[2], ".compare/trading/workflow.js"))
const address = "0x" + "0".repeat(39) + "1"
const creds = { key: "fixture", secret: "dGVzdC1zZWNyZXQ=", passphrase: "mock" }
const signer = {
  getAddress: async () => address,
  signTypedData: async () => { throw Error("unexpected wallet access") },
}
Date.now = () => 1700000000000
globalThis.fetch = () => { throw new Error("external fetch forbidden") }

async function run({ operation: op, retries, timeout, cancel, steps }) {
  const controller = new AbortController()
  const book = op === "fetchPerpsBook"
  const snapshots = op === "fetchPerpsPositionSnapshots"
  const funding = op === "listPerpsFundingHistory"
  const approvals = op === "fetchTradingApprovalsState"
  const registry = op === "fetchSessionKeys"
  const split = op === "planDirectionalSplit"
  const plan = op === "planCollateralReturn" || split
  const signed = registry || op.endsWith("Scoring")
  let calls = 0, notices = 0, signature
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    if ((signed || plan) && req.url === "https://clob.polymarket.com/auth/api-keys") return Response.json({ apiKeys: [creds.key] })
    if ((registry || plan) && req.url.startsWith("https://relayer-v2.polymarket.com/deployed?")) {
      assert.equal(new URL(req.url).searchParams.get("address").toLowerCase(), deposit)
      return Response.json({ deployed: true })
    }
    const step = steps[calls++]
    assert.ok(step)
    const batch = op === "fetchMidpoints" || op === "fetchOrdersScoring"
    const tag = op === "fetchTag"
    const perps = "https://api.perpetuals.polymarket.com/v1/info/"
    const url = book ? perps + "book?instrument_id=7&depth=100"
      : snapshots ? perps + "position-snapshots"
      : funding ? perps + "funding?end_timestamp=2000&instrument_id=7&start_timestamp=0"
      : plan ? "https://combos-rfq-collateral-return.polymarket.com" +
      (split ? "/v1/positions/plan" : "/v1/collateral-return/plan") : approvals ? "https://data-api.polymarket.com/v2/approvals?user=" + address : registry ? "https://clob.polymarket.com/v1/user/session-signers" : signed
      ? "https://clob.polymarket.com" + (batch ? "/orders-scoring" : "/order-scoring?order_id=7")
      : tag ? "https://gamma-api.polymarket.com/tags/7"
      : "https://clob.polymarket.com" + (batch ? "/midpoints" : "/midpoint?token_id=7")
    assert.equal(req.method, batch || plan || snapshots ? "POST" : "GET")
    assert.equal(req.url, url)
    if (snapshots) assert.deepEqual(await req.json(), { address, active_instrument_ids: [7] })
    if (plan) {
      assert.equal(req.headers.get("relayer_api_key"), "relay-key")
      assert.equal(req.headers.get("poly_api_key"), null)
      const expected = split ? { wallet: deposit, operation: "split", scope: "directional", max_pusd_input: "2.5" } : { wallet: deposit }
      assert.equal(await req.text(), JSON.stringify(expected))
    }
    if (batch) assert.deepEqual(await req.json(), signed ? ["7"] : [{ token_id: "7" }])
    if (signed) {
      assert.equal(req.headers.get("poly_api_key"), creds.key)
      const mac = req.headers.get("poly_signature")
      assert.ok(mac)
      signature ??= mac
      assert.equal(mac, signature)
    }
    const { status, body, type, proxy, retry, remaining } = step
    if (status === "network") throw new TypeError("connection reset")
    if (status === "timeout") return new Promise(() => {})
    const headers = { "content-type": type ?? "application/json" }
    if (proxy) headers.server = "cloudflare"
    if (retry !== undefined) headers["retry-after"] = String(retry)
    if (remaining !== undefined) headers["poly-ratelimit-remaining"] = String(remaining)
    if (cancel === "backoff") setImmediate(() => controller.abort())
    const ok = registry ? { wallet: deposit, signers: [] } : signed ? (batch ? { 7: true } : { scoring: true }) : tag ? { id: "7" } : batch ? { 7: "0.5" } : { mid: "0.5" }
    const raw = type ? body : JSON.stringify(body ?? (status === 200 ? ok : { error: "Busy now" }))
    return new Response(raw, { headers, status })
  }
  const c = createPublicClient({ fetch, onRateLimitUpdate() { notices++ } })
  const client = registry || plan ? await createSecureClient({
    fetch, signer, wallet: deposit, credentials: creds, apiKey: relayerApiKey({ address, key: "relay-key" }),
    onRateLimitUpdate() { notices++ },
  }) : signed
    ? await c.beginAuthentication({ wallet: address, credentials: creds }, signer).then(authenticateWith(signer))
    : c
  let outcome
  try {
    if (cancel === "before") controller.abort()
    const params = book ? { instrumentId: 7 }
      : snapshots ? { address, activeInstrumentIds: [7] }
      : funding ? { instrumentId: 7, start: 0, end: 2000 }
      : plan ? (split ? { maxSpend: 2.5 } : {}) : approvals ? { user: address } : signed
      ? (op === "fetchOrderScoring" ? { orderId: "7" } : { orderIds: ["7"] })
      : op === "fetchTag" ? { id: "7" } : op === "fetchMidpoint" ? { assetId: "7" } : [{ assetId: "7" }]
    const options = { retries, timeout, signal: controller.signal }
    if (registry) await client.fetchSessionKeys(options)
    else if (funding) await client.listPerpsFundingHistory(params, options).firstPage()
    else await client[op](params, options)
    outcome = "ok"
  } catch (e) {
    switch (e.name) {
      case "RequestRejectedError": {
        if (signed || plan) {
          outcome = "api " + e.status
          break
        }
        const kind = e.message.includes("blocked by Cloudflare") ? "cloudflare"
          : e.message.includes("unexpected HTML") ? "html"
            : e.message.includes("unreadable response") ? "unknown"
              : e.message.replace(/ \([^()]*\)$/, "")
        outcome = ["api", e.status, kind, e.code ?? "-", e.retryAfter ?? "-"].join(" ")
        break
      }
      case "RateLimitError": outcome = "limited " + (e.retryAfter ?? "-"); break
      case "RequestAbortedError": outcome = "cancelled"; break
      case "UnexpectedResponseError": outcome = "schema"; break
      case "UserInputError": outcome = "invalid"; break
      case "TransportError":
        outcome = e.cause?.name === "TimeoutError" ? "timeout" : "transport"
        break
      default: throw e
    }
  } finally {
    await client.closeSubscriptions()
  }
  assert.equal(steps.length, calls)
  return [op, outcome, calls, notices].join(" ")
}

for (const row of JSON.parse(readFileSync("fixtures/read_policy.json"))) console.log(await run(row))
