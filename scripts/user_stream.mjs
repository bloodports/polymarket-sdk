// User-feed bindings, matcher, initial frame and server subscription changes.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const root = process.argv[2]
const { UserEventSchema } = await import(resolve(root, "packages/bindings/dist/subscriptions/index.js"))
const { buildUserSubscribeMessage, deriveUserServerSubscription, syncUserSubscription, userMatcherFor } =
  await import(resolve(root, ".compare/clob_stream/protocol.js"))
const state = markets => deriveUserServerSubscription([{ subscription: { markets } }])
const credentials = { key: "fixture", secret: "mock", passphrase: "offline" }
function micros(s) {
  if (!s) return "-"
  const fraction = s.match(/\.(\d+)Z$/)?.[1] ?? ""
  return BigInt(Date.parse(s)) * 1000n + BigInt(fraction.padEnd(6, "0").slice(3, 6))
}
function event(type, p) {
  const values = [type, p.id, p.conditionId.toLowerCase(), p.assetId, p.side, p.price, p.timestamp]
  if (type === "order") {
    values.push(p.orderEventType, p.status ?? "-", p.originalSize, p.sizeMatched,
      micros(p.createdAt), micros(p.expiresAt), p.associateTrades?.join(",") || "-")
  } else {
    values.push(p.status.replace(/^TRADE_STATUS_/, ""), p.size, micros(p.matchedAt),
      micros(p.updatedAt), p.feeRateBps ?? "-", p.traderSide ?? "-")
    for (const m of p.makerOrders ?? []) values.push(m.orderId, m.assetId, m.side, m.price, m.matchedAmount, m.feeRateBps ?? "-")
  }
  return values.join(" ")
}
function check(row) {
  if (row.initial) {
    const frame = buildUserSubscribeMessage(state(row.initial), credentials)
    assert.deepEqual(frame.auth, { apiKey: credentials.key, secret: credentials.secret, passphrase: credentials.passphrase })
    return [frame.type, frame.markets?.join(",") ?? "all"].join(" ")
  }
  if (row.before) {
    const frames = []
    syncUserSubscription(x => frames.push(x), state(row.before), state(row.after))
    return JSON.stringify(frames)
  }
  let dropped = 0
  const filter = userMatcherFor({ markets: row.markets }), events = []
  for (const raw of Array.isArray(row.frame) ? row.frame : [row.frame]) {
    const out = UserEventSchema.safeParse(raw)
    if (!out.success) dropped++
    else if (filter(out.data)) events.push(event(out.data.type, out.data.payload))
  }
  return [dropped, ...events].join(" | ")
}
for (const row of JSON.parse(readFileSync("fixtures/user_stream.json"))) console.log(row.operation, check(row))
