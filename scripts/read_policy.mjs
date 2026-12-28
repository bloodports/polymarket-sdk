// Public per-call controls from client/src/ServiceClient.test.ts.
// The transport is synthetic. The retry policy and error translation are real.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const { createPublicClient } = await import(resolve(process.argv[2], ".compare/client_auth/clients.js"))
globalThis.fetch = () => { throw new Error("external fetch forbidden") }

async function run({ operation: op, retries, timeout, cancel, steps }) {
  const controller = new AbortController()
  let calls = 0, notices = 0
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    const step = steps[calls++]
    assert.ok(step)
    const batch = op === "fetchMidpoints"
    const tag = op === "fetchTag"
    const url = tag ? "https://gamma-api.polymarket.com/tags/7"
      : "https://clob.polymarket.com" + (batch ? "/midpoints" : "/midpoint?token_id=7")
    assert.equal(req.method, batch ? "POST" : "GET")
    assert.equal(req.url, url)
    if (batch) assert.deepEqual(await req.json(), [{ token_id: "7" }])
    const { status, body, type, proxy, retry, remaining } = step
    if (status === "network") throw new TypeError("connection reset")
    if (status === "timeout") return new Promise(() => {})
    const headers = { "content-type": type ?? "application/json" }
    if (proxy) headers.server = "cloudflare"
    if (retry !== undefined) headers["retry-after"] = String(retry)
    if (remaining !== undefined) headers["poly-ratelimit-remaining"] = String(remaining)
    if (cancel === "backoff") setImmediate(() => controller.abort())
    const ok = tag ? { id: "7" } : batch ? { 7: "0.5" } : { mid: "0.5" }
    const raw = type ? body : JSON.stringify(body ?? (status === 200 ? ok : { error: "Busy now" }))
    return new Response(raw, { headers, status })
  }
  const client = createPublicClient({ fetch, onRateLimitUpdate() { notices++ } })
  let outcome
  try {
    if (cancel === "before") controller.abort()
    const params = op === "fetchTag" ? { id: "7" } : op === "fetchMidpoint" ? { assetId: "7" } : [{ assetId: "7" }]
    await client[op](params, { retries, timeout, signal: controller.signal })
    outcome = "ok"
  } catch (e) {
    switch (e.name) {
      case "RequestRejectedError": {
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
