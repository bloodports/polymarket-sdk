// Compare the real placement workflow, down to client ID generation and each signed leg.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { replay } from "./session_socket.mjs"

const model = process.argv.includes("--fields")
const entropy = crypto.getRandomValues.bind(crypto)
crypto.getRandomValues = bytes => bytes instanceof Uint8Array && bytes.length === 16 ? bytes.fill(0xaf) : entropy(bytes)

function summary(v) {
  if (typeof v === "string") return v
  if (Array.isArray(v)) {
    return v.map(item => [item.status, item.orderId ?? "-", item.clientOrderId ?? "-", item.error ?? "-"].join(" ")).join(" | ") || "empty"
  }
  const fields = [v.tpSl?.takeProfit?.orderId ?? "-", v.tpSl?.stopLoss?.orderId ?? "-"]
  if (v.order) fields.unshift(v.order.id, v.order.clientOrderId, v.order.status)
  return fields.join(" ")
}

for (const row of JSON.parse(readFileSync("fixtures/session_orders.json"))) {
  if (model && !row.compareFields) continue
  const { operation } = row
  // The SDK unrefs timeouts. Keep the fixture process alive for the missing-event test.
  const guard = setTimeout(() => { throw Error("unresolved " + row.scenario) }, 8000)
  const { result, hash } = await replay(row, async s => {
    try {
      return await s[operation](row.params)
    } catch (e) {
      if (e.name === "InvariantError" && e.message === "Expected Perps take-profit acknowledgement.") return "invariant"
      if (e.name === "UserInputError") return "invalid"
      if (e.name === "RequestRejectedError") return "rejected"
      if (e.name === "TimeoutError" && e.message === "Perps event wait timed out.") return "timeout"
      if (e.name === "UnexpectedResponseError" ||
          e.name === "TransportError" && e.message === "Perps session unexpected response.") return "schema"
      throw e
    }
  })
  clearTimeout(guard)
  if (model) {
    assert.equal(typeof result, "object")
    for (const value of [result].flat()) console.log(JSON.stringify({ operation, value }))
  } else console.log(operation, hash ?? "-", summary(result))
}
