// Public subscribe and close actions over the real SDK's socket managers.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
const { createPublicClient, createSecureClient } = await import(resolve(process.argv[2], ".compare/client_auth/clients.js"))
const address = "0x" + "0".repeat(39) + "1"
const signer = { getAddress: async () => address, signTypedData: async () => { throw Error("offline") } }
const credentials = { key: "fixture", secret: "dGVzdC1zZWNyZXQ=", passphrase: "mock" }
const fetch = async input => {
  assert.equal(new Request(input).url, "https://clob.polymarket.com/auth/api-keys")
  return Response.json({ apiKeys: [credentials.key] })
}
globalThis.fetch = () => { throw Error("offline") }
let live, demand, confirmed, refusal
function observe(f, reply) {
  if (f.req === "unsub" || f.operation === "unsubscribe") return
  if (f.type === "market" || f.assets_ids) {
    for (const id of f.assets_ids) demand.add("m" + id)
    if (f.custom_feature_enabled) demand.add("custom")
  } else if (f.type === "user" || f.markets) {
    if (f.type === "user") assert.deepEqual(f.auth, { apiKey: credentials.key, secret: credentials.secret, passphrase: credentials.passphrase })
    for (const id of f.markets ?? ["*"]) demand.add("u" + id)
    if (f.markets?.length === 0) demand.add("u*")
  } else if (f.req === "sub") {
    for (const channel of f.chs) demand.add(channel)
  } else if (f.op === "auth") {
    assert.deepEqual(f.auth, { apiKey: credentials.key, secret: credentials.secret, passphrase: credentials.passphrase })
    if (f.chainlink_api_key) {
      assert.equal(f.chainlink_api_key, "test-provider")
      demand.add("chainlink-key")
    }
    reply({ op: "authed" })
  } else if (["subscribe", "unsubscribe"].includes(f.op)) {
    for (const { channel, filter } of f.subscriptions) {
      if (f.op === "subscribe") demand.add([channel, filter.provider, filter.symbol].join(":"))
      if (f.op === "subscribe" && filter.symbol === refusal) reply({ op: "error", channel, code: "bad_filter", status: 4011 })
      else reply({ op: f.op + "d", channel, provider: filter.provider })
    }
  } else throw Error("unexpected socket operation")
}
globalThis.WebSocket = class extends EventTarget {
  static OPEN = 1
  static CLOSING = 2
  static CLOSED = 3
  readyState = 0
  constructor(url) {
    super()
    if (new URL(url).hostname === "sports-api.polymarket.com") demand.add("sports")
    live.add(this)
    queueMicrotask(() => { this.readyState = 1; this.dispatchEvent(new Event("open")) })
  }
  send(data) {
    const f = JSON.parse(data)
    observe(f, msg => this.dispatchEvent(new MessageEvent("message", { data: JSON.stringify({ ...msg, rid: f.rid }) })))
  }
  close() {
    if (!live.delete(this)) return
    this.readyState = 3
    this.dispatchEvent(new Event("close"))
  }
}
async function run(row) {
  live = new Set()
  demand = new Set()
  confirmed = []
  refusal = row.refusal
  const c = row.secure ? await createSecureClient({ fetch, credentials, wallet: address, signer }) : createPublicClient({ fetch })
  const timeout = setTimeout(() => { throw Error("socket transcript timeout") }, 5000)
  let h
  try {
    const specs = row.subscriptions.map(spec => spec.onSubscribed ?
      { ...spec, onSubscribed: ({ symbol }) => { confirmed.push(symbol) } } : spec)
    h = await c.subscribe(specs)
    let result = [live.size, ...[...demand].sort(), "acks", ...[...new Set(confirmed)].sort()].join(" ")
    if (row.incoming) {
      assert.equal(live.size, 1)
      let count = 0
      const consume = (async () => { for await (const event of h) { assert.ok(event); count++ } })()
      await new Promise(resolve => setImmediate(resolve))
      const [socket] = live
      socket.dispatchEvent(new MessageEvent("message", { data: JSON.stringify(row.incoming) }))
      await new Promise(resolve => setImmediate(resolve))
      await h.close()
      await consume
      result += " delivered " + count
    }
    if (row.operation === "closeSubscriptions") {
      await c.closeSubscriptions()
      await c.closeSubscriptions()
    } else {
      await h.close()
      await h.close()
      // The upstream price pool can retain an idle socket after its last filter.
      await c.closeSubscriptions()
    }
    assert.equal(live.size, 0)
    return result
  } catch (e) {
    if (row.refusal && e.name === "RequestRejectedError") return "rejected"
    if (e.name === "UserInputError" || e.message.includes("requires a secure client")) return "invalid"
    throw e
  } finally {
    await c.closeSubscriptions()
    if (h) await h.close()
    clearTimeout(timeout)
    assert.equal(live.size, 0)
  }
}
for (const row of JSON.parse(readFileSync("fixtures/mixed_feeds.json"))) console.log(row.operation, await run(row))
