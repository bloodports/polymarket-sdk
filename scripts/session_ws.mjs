import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { schemas } from "./perps_oracle.mjs"
import { replay } from "./session_socket.mjs"

async function run(row, malformed) {
  const op = row.operation
  const { result, hash } = await replay(row, async (s, closeCount) => {
    if (op === "connect") return "ready"
    if (op === "credentials") return [s.credentials.proxy, s.credentials.expiresAt].join(" ")
    if (op === "builder_attribution") return [s.builderAttribution.builderAddress, s.builderAttribution.feeRate].join(" ")
    if (op === "closed" || op === "close") {
      const before = s.closed
      await s.close()
      return op === "closed" ? [before, s.closed].join(" ") : String(closeCount())
    }
    const p = row.params
    let fields
    if (op.startsWith("execute")) {
      const request = { op: ["updateMargin", [p.instrumentId, p.amount]] }
      if (op === "executeCommand") fields = [(await s.executeCommand(request, schemas.PerpsCommandAckSchema)).status]
      else {
        const [ack, event] = await s.executeCommandWithEvent(request, schemas.PerpsCommandAckSchema, e => e.channel === "orders")
        fields = [ack.status, event.payload.id]
      }
    } else {
      const v = await s[op](p)
      fields = {
        cancelOrder: () => [v.orderId],
        cancelOrders: () => [v[0].orderId, v[1].error],
        updateLeverage: () => [v.instrumentId, v.leverage, v.crossMargin],
        updateLeverages: () => [v[0].instrumentId, v[0].leverage, v[1].instrumentId, v[1].error],
        updateMargin: () => ["ok"],
        postOrders: () => [v[0].orderId, v[1].error],
        placeOrder: () => [v.order.id, v.order.filledQuantity],
        placePositionTpSl: () => [v.tpSl.takeProfit.orderId],
      }[op]()
    }
    assert.equal(fields.join(" "), row.expected, op)
    return fields.join(" ")
  }, malformed)
  return hash ? hash + " " + result : result
}

for (const row of JSON.parse(readFileSync("fixtures/session_ws.json"))) {
  const result = await run(row, false)
  if (row.wire) await assert.rejects(() => run(row, true), e => e.name === "TransportError" && e.message === "Perps session unexpected response.")
  else assert.equal(result, row.expected)
  console.log(row.operation, result)
}
