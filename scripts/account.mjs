// Public, synthetic vectors exclusively. The only transport is this in-memory fake.
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import assert from "node:assert/strict"

const root = process.argv[2]
const { WalletType } = await import(resolve(root, "packages/bindings/dist/gamma/index.js"))
const refs = name => import(resolve(root, ".compare/account/actions", name + ".js"))
const actions = { ...await refs("account"), ...await refs("orders/cancel"), ...await refs("order-heartbeats") }
const { buildHmacSignature } = await import(resolve(root, ".compare/account/hmac.js"))
const order = o => [o.id, o.assetId, o.price, o.sizeMatched, o.associateTrades[0]]
const micros = iso => {
  const match = iso.match(/^(.+)\.(\d{6})Z$/)
  assert.ok(match, iso)
  return BigInt(Date.parse(match[1] + "Z")) * 1000n + BigInt(match[2])
}
const cancel = r => [r.canceled[0], ...Object.entries(r.notCanceled)[0]]
const project = {
  sendOrderHeartbeat: r => [r.heartbeatId],
  cancelOrder: cancel,
  cancelOrders: cancel,
  cancelMarketOrders: cancel,
  cancelAll: cancel,
  cancelWalletOrders: cancel,
  cancelAllWalletOrders: cancel,
  fetchClosedOnlyMode: v => [v],
  fetchBalanceAllowance: v => [v.balance, Object.values(v.allowances)[0]],
  listOpenOrders: order,
  fetchOrder: order,
  listWalletOpenOrders: o => [o.id, o.signerAddress, o.makerAddress],
  listAccountTrades: t => [t.id, t.assetId, micros(t.matchedAt), t.makerOrders[0].orderId],
  fetchNotifications: v => [v.id],
  dropNotifications: () => ["empty"],
  fetchOrderScoring: v => [v],
  fetchOrdersScoring: v => [v['a"b'], v.c],
  fetchRewardPercentages: v => Object.entries(v)[0],
  listUserEarningsForDay: e => [e.conditionId, e.earnings],
  fetchTotalEarningsForUserForDay: e => [e.earnings, e.nativeEarnings, e.sponsoredEarnings],
  listUserEarningsAndMarketsConfig: e => [e.earningPercentage, e.earnings[0].earnings],
}
const account = { signerType: "OWNER", walletType: WalletType.DEPOSIT_WALLET }
const synthetic = Buffer.from("test-secret").toString("base64")
const sorted = target => {
  const url = new URL(target, "https://fixture.invalid")
  url.searchParams.sort()
  return url.href
}
for (const row of JSON.parse(readFileSync("fixtures/account.json"))) {
  const { operation: op, params, response, expected, target, method, body } = row
  let signature
  const invoke = async payload => {
    let count = 0
    const send = verb => async (path, opts) => {
      count++
      assert.equal(verb, method)
      if (op === "sendOrderHeartbeat") assert.equal(opts.retry, false)
      if (op.startsWith("cancel")) assert.equal(opts.rateLimitBucket, "cancel")
      const actual = opts.params?.size ? path + "?" + opts.params : path
      assert.equal(sorted(actual), sorted(target), op)
      const sent = opts.json === undefined ? "" : JSON.stringify(opts.json)
      assert.equal(sent, body)
      signature = await buildHmacSignature(synthetic, 1700000000, verb, path, sent)
      return opts.schema?.parse(payload)
    }
    const secureClob = { get: send("GET"), del: send("DELETE"), postRead: send("POST"), post: send("POST") }
    const result = actions[op]({ account, secureClob }, params)
    const page = op.startsWith("list")
    const value = await (page ? result.firstPage() : result)
    assert.equal(count, 1)
    if (page) assert.ok(!value.hasMore && value.nextCursor === undefined)
    return page ? value.items[0] : Array.isArray(value) ? value[0] : value
  }
  const value = await invoke(response)
  const fields = project[op](value).join(" ")
  assert.equal(fields, expected, op)
  if (op !== "dropNotifications") {
    await assert.rejects(() => invoke(false), error => error.name === "ZodError")
  }
  if (op === "fetchOrder") {
    await assert.rejects(() => invoke(null), error => error.status === 404)
  }
  if (process.argv.includes("--fields")) console.log(JSON.stringify({ operation: op, value }))
  else console.log(op, fields, signature)
}
const unreachable = { account, secureClob: {} }
for (const [action, params] of [
  ["listOpenOrders", { assetId: "3" }],
  ["listWalletOpenOrders", { signerAddresses: [] }],
  ["dropNotifications", { ids: [] }],
  ["cancelOrders", { orderIds: [] }],
  ["cancelOrders", { orderIds: Array(3001).fill("a") }],
  ["cancelMarketOrders", {}],
  ["cancelWalletOrders", { orderIds: ["bad"] }],
  ["cancelWalletOrders", { orderIds: Array(1001).fill("0x" + "1".repeat(64)) }],
]) {
  await assert.rejects(async () => actions[action](unreachable, params), e => e.name === "UserInputError")
}

for (const clientAccount of [
  { ...account, signerType: "SESSION_KEY" },
  { ...account, walletType: WalletType.EOA },
]) {
  const mock = { account: clientAccount, secureClob: {} }
  await assert.rejects(() => actions.cancelAllWalletOrders(mock), e => e.name === "UserInputError")
}
