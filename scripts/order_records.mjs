// Restore portable fields and exercise real post methods against intercepted HTTP.
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import { createRequire } from "node:module"
import { replay } from "./clob_replay.mjs"

const root = resolve(process.argv[2], "packages/client")
const require = createRequire(resolve(root, "package.json"))
const { createExchangeOrderTypedDataPayload } = await import(resolve(root, ".compare/exchange.js"))
const { getSignPayload } = require("ox/TypedData")
const domain = { chainId: 137, exchange: "0xe3333700cA9d93003F00f0F71f8515005F6c00Aa", protocolVersion: "3" }
function digest(order) {
  return getSignPayload(createExchangeOrderTypedDataPayload({ domain, order }))
}
function project(r) {
  return Object.fromEntries(Object.keys(r).sort().map(k => [k, r[k]]))
}
for (const row of JSON.parse(readFileSync("fixtures/order_records.json"))) {
  const batch = row.operation === "postOrders"
  const orders = row.repeat ? Array(row.repeat).fill(row.orders[0]) : batch ? row.orders : [row.order]
  const params = batch ? orders : orders[0]
  const sample = { method: "POST", response: row.body }
  const answer = await replay({ ...row, params }, sample, true, result => {
    const all = batch ? result : [result]
    return [...new Set(orders.map(digest)), JSON.stringify(all.map(project))].join(" ")
  })
  console.log(row.operation, answer)
}
