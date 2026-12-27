// Validate wire envelopes and ask the real TypeScript PriceSession what a
// new listener would receive after a series of in-order and late updates.
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
const root = process.argv[2]
const { PolyboltEnvelopeSchema, parsePolyboltEvent } = await import(resolve(root, "packages/bindings/dist/subscriptions/index.js"))
const { PriceSession } = await import(resolve(root, ".compare/price_stream/session.js"))

function show(e) {
  const p = e.payload
  const head = [e.topic.replace("prices.", "price."), e.timestamp, e.seq, e.dropped, p.symbol.toLowerCase(), p.source,
    p.marketStatus, p.windowSeconds, p.receivedAt, p.isCarriedForward, e.type].map(v => v ?? "-")
  return [...head, ...(p.data ?? [p]).map(x => x.timestamp + "=" + x.value)].join(" ")
}
async function check({ frames }) {
  const events = frames.map(raw => {
    const envelope = PolyboltEnvelopeSchema.safeParse(raw)
    return envelope.success ? parsePolyboltEvent(envelope.data) : undefined
  })
  if (events.some(e => !e)) return "drop"
  if (events.length === 1) return show(events[0])
  let socket, cached
  const session = new PriceSession({
    async open(callbacks) { socket = callbacks }, async authorize() {},
    async change() { return [] }, async close() {},
  })
  const { topic, payload } = events[0]
  const key = { key: topic, topic, symbol: payload.symbol.toLowerCase(), windowSeconds: payload.windowSeconds }
  try {
    await session.add(key, { event() {}, end() {} })
    for (const event of events) socket.event(event)
    await session.add(key, { event(e) { cached = e }, end() {} })
    return show(cached)
  } finally { await session.close() }
}

const keepAlive = setInterval(() => {}, 1000)
try {
  for (const row of JSON.parse(readFileSync("fixtures/price_stream.json"))) console.log(row.operation, await check(row))
} finally { clearInterval(keepAlive) }
