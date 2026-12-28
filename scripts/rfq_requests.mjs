// Exercise the SDK's real L2 and local builder resolvers with synthetic credentials.
import assert from "node:assert/strict"
import { createHmac } from "node:crypto"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const load = name => import(resolve(process.argv[2], ".compare/rfq_requests", name + ".js"))
const { createPublicClient } = await load("clients")
const { authenticateWith } = await load("workflow")
const { builderApiKey } = await load("node")
const { fetchRfqStatus } = await load("actions/rfq")
const address = "0x" + "0".repeat(39) + "1"
const creds = { key: "fixture", secret: "dGVzdC1zZWNyZXQ=", passphrase: "mock" }
const apiKey = builderApiKey({ key: "builder", secret: "YnVpbGRlcg==", passphrase: "stub" })
const root = "https://combos-rfq-gateway-builder.polymarket.com"
const mac = (key, message) => createHmac("sha256", key).update(message).digest("base64")
  .replaceAll("+", "-").replaceAll("/", "_")
Date.now = () => 1700000000000
globalThis.crypto.getRandomValues = bytes => { bytes.fill(0); bytes[bytes.length - 1] = 42; return bytes }
globalThis.fetch = () => { throw new Error("external fetch forbidden") }

async function run(row, probe) {
  const requests = row.requests.slice()
  let signatures = 0
  const signer = {
    getAddress: async () => address,
    signTypedData: async t => {
      assert.equal(++signatures, 1)
      assert.equal(t.domain.chainId, 137)
      assert.equal(t.primaryType, "Order")
      assert.equal(String(t.message.timestamp), "1700000000")
      assert.equal(String(t.message.salt), "42")
      return "0x" + "ab".repeat(64) + "1b"
    },
  }
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    if (req.url === "https://clob.polymarket.com/auth/api-keys") return Response.json({ apiKeys: [creds.key] })
    if (probe) probe.sent++
    const step = requests.shift() ?? (probe ? row.requests[1] : undefined)
    assert.equal(req.url, root + step.path)
    assert.equal(req.method, step.body ? "POST" : "GET")
    const body = await req.text()
    const message = "1700000000" + req.method + step.path + body
    assert.equal(req.headers.get("poly_signature"), mac("test-secret", message))
    if (step.body) {
      assert.deepEqual(JSON.parse(body), JSON.parse(step.body))
      assert.equal(req.headers.get("poly_builder_signature"), mac("builder", message))
    } else assert.equal(req.headers.get("poly_builder_api_key"), null)
    if (probe) {
      probe.checked++
      if (step.path.endsWith("/accept")) {
        assert.equal(body, probe.first ?? body)
        probe.first = body
        assert.ok(++probe.attempts <= 5, "unexpected retry loop")
        return new Response(probe.body, { status: probe.status, headers: { "content-type": "application/json" } })
      }
    }
    return Response.json(step.response, { status: step.status ?? 200 })
  }
  const c = createPublicClient({ fetch, apiKey })
  const s = await c.beginAuthentication({ wallet: address, credentials: creds }, signer).then(authenticateWith(signer))
  try {
    const p = row.params
    switch (row.operation) {
      case "requestComboQuote": {
        const { rfqId, quote: q, reason } = await s.requestComboQuote(p)
        return q ? [rfqId, q.rfqId, q.quoteId, q.direction, q.builderCode, q.expiresAt, q.positionId,
          q.makerAmount, q.takerAmount, q.blendedPrice, q.totalRequired, q.netReceive ?? "-"] : [rfqId, reason]
      }
      case "acceptComboQuote": {
        const { quote } = await s.requestComboQuote(p)
        const a = await s.acceptComboQuote(quote)
        return [a.status, a.rfqId, a.takerOrderHash ?? "-", a.reason ?? "-", a.error?.code ?? "-", a.error?.message ?? "-"]
      }
      case "fetch_rfq_status": {
        const v = await fetchRfqStatus(s, p)
        return [v.rfqId, v.status, v.txHash ?? "-", v.takerOrderHash ?? "-", v.error?.code ?? "-", v.error?.message ?? "-"]
      }
      case "waitForComboFill": {
        const r = await s.waitForComboFill(p)
        return [r.rfqId, r.status, r.txHash ?? "-", r.error?.code ?? "-", r.error?.message ?? "-"]
      }
      default: throw Error("unknown RFQ action")
    }
  } catch (e) {
    if (probe && probe.attempts) {
      if (e.name === "UnexpectedResponseError") return ["schema"]
      if (e.name === "RateLimitError") return ["rate_limit"]
      if (e.name === "RfqRequestRejectedError") return [e.code === "rfq_outcome_unknown" ? "uncertain" : "rejected"]
    }
    if (row.invalid && e.name === "UnexpectedResponseError") return ["schema"]
    if (row.rejection === "input" && e.name === "UserInputError") return ["input"]
    if (row.rejection === "rejected" && e.name === "RfqRequestRejectedError") return ["rejected", e.status, e.code]
    throw e
  } finally {
    await s.closeSubscriptions()
    if (probe) {
      assert.equal(probe.checked, probe.sent)
      assert.equal(probe.sent, probe.attempts + 1)
      assert.ok(probe.attempts >= 1 && probe.attempts <= 5)
    }
    assert.equal(requests.length, 0)
    assert.equal(signatures, row.operation === "acceptComboQuote" ? 1 : 0)
  }
}
const rows = JSON.parse(readFileSync("fixtures/rfq_requests.json"))
if (process.argv[3] === "--uncertain") {
  const example = rows[6] // Standard BUY quote and acceptance. Change only the acceptance reply.
  assert.equal(example.operation, "acceptComboQuote")
  assert.equal(example.requests.length, 2)
  for (const row of JSON.parse(readFileSync("fixtures/rfq_uncertain.json"))) {
    assert.equal(row.operation, example.operation)
    const probe = { ...row, sent: 0, checked: 0, attempts: 0 }
    const result = await run(example, probe)
    console.log(row.operation, row.status, probe.attempts, result[0])
  }
} else {
  for (const row of rows) console.log(row.operation, ...(await run(row)))
}
