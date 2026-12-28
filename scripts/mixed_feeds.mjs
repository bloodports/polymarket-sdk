// Public subscribe and close actions over the real SDK's socket managers.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import { show } from "./price_event.mjs"
const { createPublicClient, createSecureClient } = await import(resolve(process.argv[2], ".compare/client_auth/clients.js"))
const address = "0x" + "0".repeat(39) + "1"
const signer = { getAddress: async () => address, signTypedData: async () => { throw Error("offline") } }
const credentials = { key: "fixture", secret: "dGVzdC1zZWNyZXQ=", passphrase: "mock" }
const fetch = async input => {
  assert.equal(new Request(input).url, "https://clob.polymarket.com/auth/api-keys")
  return Response.json({ apiKeys: [credentials.key] })
}
globalThis.fetch = () => { throw Error("offline") }
let live, demand, confirmed, refusal, openings, writes, fault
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
    if (fault?.fault === f.op && f.subscriptions[0].filter.symbol === "ethusd") {
      const current = fault
      fault = undefined
      if (current.partial) reply({ op: f.op + "d", channel: "price.crypto", provider: "pyth" })
      reply({ op: "error", code: current.code })
      return
    }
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
    openings++
    live.add(this)
    queueMicrotask(() => { this.readyState = 1; this.dispatchEvent(new Event("open")) })
  }
  send(data) {
    const f = JSON.parse(data)
    writes.push(wireOp(f))
    observe(f, msg => this.dispatchEvent(new MessageEvent("message", { data: JSON.stringify({ ...msg, rid: f.rid }) })))
  }
  close() {
    if (!live.delete(this)) return
    this.readyState = 3
    this.dispatchEvent(new Event("close"))
  }
}
function wireOp(f) {
  const operation = { subscribe: "+", unsubscribe: "-", sub: "+", unsub: "-" }[f.operation ?? f.req ?? f.op] ?? "="
  const keys = f.assets_ids ?? f.markets ?? f.chs ?? f.subscriptions?.map(s => s.filter.symbol) ?? []
  const custom = f.custom_feature_enabled ? "!" : ""
  return operation + (f.op === "auth" ? "auth" : [...keys].sort().join(",")) + custom
}

async function priceRejoin(c, row) {
  const anchor = await c.subscribe(row.subscriptions)
  const first = await c.subscribe(row.second)
  const [socket] = live
  const send = frame => socket.dispatchEvent(new MessageEvent("message", { data: JSON.stringify(frame) }))
  let second
  try {
    send(row.frames[0])
    const events = first[Symbol.asyncIterator]()
    assert.equal((await events.next()).value.seq, row.frames[0].seq)
    if (!row.overlap) await first.close()
    second = await c.subscribe(row.second)
    if (row.overlap) await first.close()
    assert.equal(live.size, 1)
    assert.equal(openings, 1)
    const trace = writes.join("/")
    send(row.frames[1])
    const received = []
    const reader = (async () => { for await (const event of second) received.push(show(event)) })()
    await new Promise(resolve => setImmediate(resolve))
    await second.close()
    await reader
    assert.equal(received.length, row.overlap ? 2 : 1)
    return openings + " shared " + [trace, ...received].join(" | ")
  } finally {
    if (second) await second.close()
    await first.close()
    await anchor.close()
  }
}

async function priceRefusal(c, row) {
  const interest = (...symbols) => ({ topic: "prices.crypto", provider: "pyth", symbols })
  const original = await c.subscribe([interest("btcusd")])
  try {
    let outcome
    const newcomer = c.subscribe([interest("ethusd", "solusd")])
    if (row.fault === "subscribe") {
      await assert.rejects(newcomer, e => e.name === "RequestRejectedError" && e.code === row.code)
      outcome = row.code
    } else {
      await (await newcomer).close()
      outcome = "reconnected"
    }
    // The test timeout bounds connection backoff and operation pacing.
    while (writes.length < (row.fault === "subscribe" ? 4 : 6)) {
      await new Promise(resolve => setTimeout(resolve, 5))
    }
    assert.equal(fault, undefined)
    assert.equal(live.size, 1)
    const [socket] = live
    socket.dispatchEvent(new MessageEvent("message", { data: JSON.stringify(row.frames[0]) }))
    const { value } = await original[Symbol.asyncIterator]().next()
    return [outcome, openings, writes.join("/"), value.payload.symbol.toLowerCase()].join(" ")
  } finally { await original.close() }
}

async function priceRouting(c, row) {
  const symbol = i => i ? "asset" + i + "usd" : "btcusd"
  const spec = (size, from) => ({ topic: "prices.crypto", provider: "pyth",
    symbols: Array.from({ length: size }, (_, i) => symbol(i + from)) })
  const first = await c.subscribe([spec(row.size, 0)])
  const [socket] = live
  let second
  try {
    assert.equal(openings, 1)
    socket.dispatchEvent(new MessageEvent("message", { data: JSON.stringify(row.frames[0]) }))
    await new Promise(resolve => setImmediate(resolve))
    second = await c.subscribe([row.add === 0 ? spec(1, 0) : spec(row.add, row.size)])
    assert.equal(openings, live.size)
    assert.ok(live.has(socket))
    return [openings, "sockets", demand.size, "keys"].join(" ")
  } finally {
    if (second) await second.close()
    await first.close()
  }
}

async function priceReplay(c, row, specs) {
  const first = await c.subscribe(specs)
  const [socket] = live
  let second
  try {
    for (const frame of row.frames) {
      socket.dispatchEvent(new MessageEvent("message", { data: JSON.stringify(frame) }))
      await new Promise(resolve => setImmediate(resolve))
    }
    second = await c.subscribe(row.second.map(spec => ({
      ...spec, onSubscribed: ({ symbol }) => confirmed.push(symbol),
    })))
    assert.equal(openings, 1)
    assert.equal(live.size, 1)
    assert.equal(confirmed.length, 2)
    assert.equal(writes.length, 2)
    const received = []
    const reader = (async () => { for await (const event of second) received.push(event) })()
    await new Promise(resolve => setImmediate(resolve))
    await second.close()
    await reader
    assert.equal(received.length, 1)
    assert.equal(received[0].type, "subscribe")
    return show(received[0])
  } finally {
    if (second) await second.close()
    await first.close()
  }
}

async function churn(c, row, specs) {
  const first = await c.subscribe(specs)
  const other = row.second.map(spec => spec.onSubscribed ?
    { ...spec, onSubscribed: ({ symbol }) => { confirmed.push(symbol) } } : spec)
  const second = await c.subscribe(other)
  assert.equal(live.size, 1)
  assert.equal(openings, 1)
  const acks = [...specs, ...other].filter(s => s.onSubscribed).length
  assert.equal(confirmed.length, acks)
  const [socket] = live
  const deliver = value => socket.dispatchEvent(new MessageEvent("message", { data: JSON.stringify(value) }))
  const counts = [0, 0]
  async function read(h, i) {
    for await (const event of h) { assert.ok(event); counts[i]++ }
  }
  const left = read(first, 0)
  const right = read(second, 1)
  await new Promise(resolve => setImmediate(resolve))
  deliver(row.incoming)
  await new Promise(resolve => setImmediate(resolve))
  await first.close()
  await left
  assert.equal(live.size, 1)
  assert(live.has(socket))
  const previous = counts[1]
  deliver(row.after)
  await new Promise(resolve => setImmediate(resolve))
  const trace = writes.join("/") || "none"
  await second.close()
  await right
  return [openings, "shared", trace, "acks", acks, "delivered", counts[0], previous, counts[1] - previous].join(" ")
}

async function run(row) {
  openings = 0
  writes = []
  live = new Set()
  demand = new Set()
  confirmed = []
  refusal = row.refusal
  fault = row.fault ? row : undefined
  const c = row.secure ? await createSecureClient({ fetch, credentials, wallet: address, signer }) : createPublicClient({ fetch })
  const timeout = setTimeout(() => { throw Error("socket transcript timeout") }, 5000)
  let h
  try {
    if ("overlap" in row) return await priceRejoin(c, row)
    if (row.fault) return await priceRefusal(c, row)
    if (row.size) return await priceRouting(c, row)
    const specs = row.subscriptions.map(spec => spec.onSubscribed ?
      { ...spec, onSubscribed: ({ symbol }) => { confirmed.push(symbol) } } : spec)
    if (row.frames) return await priceReplay(c, row, specs)
    if (row.second) return await churn(c, row, specs)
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
const routing = process.argv[3] === "--routing"
const refusals = process.argv[3] === "--refusals"
const rejoins = process.argv[3] === "--rejoins"
const replay = rejoins || refusals || routing || process.argv[3] === "--replays"
const source = replay ? JSON.parse(readFileSync("fixtures/price_stream.json")) : []
const suite = rejoins ? "price_rejoins" : refusals ? "price_refusals" : routing ? "price_routing" : replay ? "price_replays" : "mixed_feeds"
for (const row of JSON.parse(readFileSync("fixtures/" + suite + ".json"))) {
  if (replay) row.frames = source[row.source - 1].frames
  console.log(row.operation, await run(row))
}
