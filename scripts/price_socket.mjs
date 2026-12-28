// The published PolyboltConnection still handles every write and read.
// A local WebSocket only acknowledges fixture operations. No live endpoint.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
const base = resolve(process.argv[2], ".compare/price_stream")
const { PolyboltConnection } = await import(resolve(base, "socket.js"))
const { subscriptionsFor } = await import(resolve(base, "protocol.js"))
const credentials = { key: "key", secret: "mock", passphrase: "offline" }
let current
globalThis.WebSocket = class extends EventTarget {
  static OPEN = 1
  static CLOSING = 2
  static CLOSED = 3
  readyState = 0
  constructor(url) {
    super()
    assert.equal(url, "wss://prices.invalid")
    queueMicrotask(() => { this.readyState = 1; this.dispatchEvent(new Event("open")) })
  }
  send(data) {
    const { row, out } = current
    const frame = JSON.parse(data)
    const { op, rid, subscriptions } = frame
    const reply = v => this.dispatchEvent(new MessageEvent("message", { data: JSON.stringify({ ...v, rid }) }))
    if (op === "auth") {
      assert.deepEqual(frame.auth, { apiKey: credentials.key, secret: credentials.secret, passphrase: credentials.passphrase })
      const key = row.provider === "chainlink" ? "chainlink-key" : undefined
      assert.equal(frame.chainlink_api_key, key)
      out.push("auth-" + rid + (key ? "-key" : ""))
      reply(row.auth ? { op: "error", code: row.auth } : { op: "authed" })
      return
    }
    out.push(op + "-" + rid + "=" + JSON.stringify(subscriptions))
    if (row.batchError) return reply({ op: "error", code: row.batchError })
    const messages = subscriptions.map(({ channel }, i) => row.reject === i
      ? { channel, op: "error", code: "bad_filter" }
      : { channel, op: op + "d", provider: "fallback" })
    for (const msg of row.reorder ? messages.reverse() : messages) reply(msg)
    // An out-of-order success ack is ignored in TS. Follow it with the
    // missing in-order reply, which the other decoders ignore once complete.
    if (row.reorder) reply(messages[0])
  }
  close() {
    this.readyState = 3
    this.dispatchEvent(new Event("close"))
  }
}
async function check(row) {
  const out = [], provider = row.provider
  current = { row, out }
  const socket = new PolyboltConnection({ url: "wss://prices.invalid", credentials, provider, apiKey: "chainlink-key" })
  const keys = row.filters.flatMap(({ topic, symbol }) => subscriptionsFor(topic.startsWith("prices.crypto")
    ? { topic, provider, symbols: [symbol] } : { topic, provider, symbol }))
  const names = new Map(keys.map(k => [k.key, k.symbol]))
  await socket.open({ event() {}, disconnected() {}, subscribed(k, v) {
    assert.equal(v.symbol, k.symbol)
    assert.equal(v.provider, "fallback")
  } })
  try {
    await socket.authorize()
    const result = await socket.change("subscribe", keys)
    for (const part of result) out.push(names.get(part.key) + "=" + part.error.code)
    if (row.unsubscribe) await socket.change("unsubscribe", keys)
    out.push("done")
  } catch (e) {
    if (!e.code) throw e
    out.push("error=" + e.code)
  } finally { await socket.close() }
  return out.join(" ")
}
const keepAlive = setInterval(() => {}, 1000)
try {
  for (const row of JSON.parse(readFileSync("fixtures/price_socket.json"))) console.log(row.operation, await check(row))
} finally { clearInterval(keepAlive) }
