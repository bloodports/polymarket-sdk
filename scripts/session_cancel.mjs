// Deterministic retries through the full TS session. Capture each signed subset in order.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { replay } from "./session_socket.mjs"

function failure(e) {
  switch (e.name) {
    case "OperationAbortedError": return "cancelled"
    case "UserInputError": return "invalid"
    case "RequestRejectedError": return "rejected"
    case "UnexpectedResponseError": return "schema"
    case "TransportError":
      assert.equal(e.message, "Perps session unexpected response.")
      return "schema"
    default: throw e
  }
}
function item(v) {
  return [v.status, v.orderId ?? "-", v.clientOrderId ?? "-", v.error ?? "-"].join(" ")
}

const random = Math.random
for (const row of JSON.parse(readFileSync("fixtures/session_cancel.json"))) {
  const params = { ...row.params }
  if (params.signal) {
    const controller = new AbortController()
    if (params.signal === "aborted") controller.abort()
    if (params.signal === "after") row.onReply = () => controller.abort()
    params.signal = controller.signal
  }
  const { operation } = row
  const { result, hashes } = await replay(row, async s => {
    Math.random = () => row.hold ? 0.99 : 0
    try {
      const values = [await s[operation](params)].flat()
      return { values, text: values.map(item).join(" | ") }
    } catch (e) {
      if (e.name === "PerpsCancelRetryError") {
        const cause = failure(e.cause)
        const suffix = " interrupted " + cause + " " + e.pendingIndexes.join(",")
        return { values: e.results, text: e.results.map(item).join(" | ") + suffix }
      }
      return { text: failure(e) }
    } finally {
      Math.random = random
    }
  })
  if (process.argv.includes("--fields")) {
    if (row.compareFields)
      for (const value of result.values) console.log(JSON.stringify({ operation, value }))
  } else console.log(operation, hashes.join("/") || "-", result.text)
}
