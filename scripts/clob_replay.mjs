// Exercise public clients, with or without authentication, on synthetic requests.
// No RPC, wallet signing, live HTTP or real keys are available to these cases.
import assert from "node:assert/strict"
import { checkpoint } from "./cursor_bridge.mjs"
import { resolve } from "node:path"

const { createPublicClient } = await import(resolve(process.argv[2], ".compare/trading/clients.js"))
const { authenticateWith } = await import(resolve(process.argv[2], ".compare/trading/workflow.js"))
const { createSecureClient } = await import(resolve(process.argv[2], ".compare/session_keys/clients.js"))
const { relayerApiKey } = await import(resolve(process.argv[2], ".compare/session_keys/authorization.js"))
const address = "0x" + "0".repeat(39) + "1"
const creds = { key: "fixture", secret: "dGVzdC1zZWNyZXQ=", passphrase: "mock" }
const signer = {
  getAddress: async () => address,
  signTypedData: async () => { throw Error("unexpected wallet access") },
}

Date.now = () => 1700000000000
globalThis.fetch = () => { throw Error("external fetch forbidden") }

function target(route) {
  const url = new URL(route, "https://fixture.invalid")
  const escape = s => encodeURIComponent(s).replace(/[!'()*]/g, c =>
    "%" + c.charCodeAt(0).toString(16).toUpperCase())
  url.searchParams.sort()
  const items = [...url.searchParams].map(([k, v]) => escape(k) + "=" + escape(v))
  return url.pathname + (items.length ? "?" + items.join("&") : "")
}

export async function replay(row, sample, secure, project) {
  const { operation: op, params, resume, status = 200 } = row
  const requests = []
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    const url = new URL(req.url)
    if (row.wallet && url.origin === "https://relayer-v2.polymarket.com" && url.pathname === "/deployed") {
      assert.equal(req.method, "GET")
      assert.equal(url.searchParams.get("address").toLowerCase(), row.wallet)
      assert.equal(req.headers.get("poly_api_key"), null)
      return Response.json({ deployed: true })
    }
    assert.equal(url.origin, "https://clob.polymarket.com")
    if (url.pathname === "/auth/api-keys" && secure) return Response.json({ apiKeys: [creds.key] })
    assert.equal(req.method, sample.method ?? "GET")
    assert.equal(req.headers.get("poly_api_key"), secure ? creds.key : null)
    const signature = req.headers.get("poly_signature")
    if (secure) assert.ok(signature && req.headers.get("poly_timestamp") === "1700000000")
    requests.push(target(req.url) + (secure ? "#" + signature : ""))
    assert.ok(requests.length <= (resume ? 2 : 1))
    if ("body" in row) return Response.json(row.body, { status })
    if (!resume) return Response.json(sample.response)
    const end = op === "listWalletOpenOrders" ? "" : "LTE="
    return Response.json({ ...sample.response, next_cursor: requests.length === 1 ? row.marker ?? "new+" : end })
  }
  const c = createPublicClient({ fetch })
  const client = row.wallet
    ? await createSecureClient({ fetch, signer, wallet: row.wallet, credentials: creds,
      apiKey: relayerApiKey({ address, key: "relay-key" }) })
    : secure
    ? await c.beginAuthentication({ wallet: address, credentials: creds }, signer).then(authenticateWith(signer))
    : c
  try {
    const action = client[op](params)
    const page = await (op.startsWith("list") ? action.firstPage() : action)
    const response = row.body ?? sample.response
    if (op.startsWith("cancel")) {
      assert.deepEqual(page.canceled, response.canceled)
      assert.deepEqual(page.notCanceled, response.not_canceled)
    }
    if (op === "sendOrderHeartbeat") assert.equal(page.heartbeatId, response.heartbeat_id)
    if (row.size !== undefined) assert.equal(page.length, row.size)
    if (resume) {
      assert.equal(page.nextCursor, row.marker ?? "new+")
      const last = await action.from(checkpoint(op, page.nextCursor)).firstPage()
      assert.equal(last.hasMore, false)
    }
    assert.equal(requests.length, resume ? 2 : 1)
    return requests.join(" ") + (project ? " " + project(page) : "")
  } catch (e) {
    if (e.name === "OrderHeartbeatMismatchError") return "mismatch " + JSON.stringify(e.heartbeatId)
    if (e.name === "RequestRejectedError") {
      if (e.restriction) return [e.restriction, e.retryAfter ?? "-"].join(" ")
      return "api " + e.status
    }
    if (e.name === "UnexpectedResponseError" || e.name === "ZodError") return "schema"
    if (e.name === "UserInputError" && !requests.length) return "invalid"
    throw e
  } finally {
    await client.closeSubscriptions()
  }
}
