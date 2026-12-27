// Script the browser WebSocket interface, retaining the pinned SDK's real lifecycle.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { PerpsSession, restUrl, wsUrl, credentials, schemas, checkCommand } from "./perps_oracle.mjs"

const channels = ["balances", "portfolio", "orders", "fills", "funding", "deposits", "withdrawals", "notifications", "tpsl"]
async function run(row, malformed) {
  const op = row.operation
  let closes = 0, calls = 0, reads = 0, hash
  globalThis.WebSocket = class Socket extends EventTarget {
    static OPEN = 1
    static CLOSED = 3
    constructor(url) {
      super()
      assert.equal(url, wsUrl)
      queueMicrotask(() => { this.readyState = 1; this.dispatchEvent(new Event("open")) })
    }
    send(text) {
      const frame = JSON.parse(text)
      const id = ++calls
      const emit = data => this.dispatchEvent(new MessageEvent("message", { data: JSON.stringify(data) }))
      if (id === 1) {
        const { proxy, secret } = credentials
        assert.deepEqual(frame, { id, req: "post", op: { type: "auth", args: { proxy, secret } } })
        emit({ id, data: { status: "ok" } })
      } else if (id === 2) {
        assert.deepEqual(frame, { id, req: "sub", chs: channels })
        emit({ id, data: [{ status: "ok" }] })
      } else {
        assert.equal(id, 3)
        assert.equal(frame.id, id)
        assert.equal(frame.req, "post")
        hash = checkCommand(frame, row)
        if (row.event && row.before) emit(row.event)
        emit({ id, data: malformed ? {} : row.response })
        if (row.event && !row.before) emit(row.event)
      }
    }
    close() {
      closes++
      this.readyState = 3
      this.dispatchEvent(new Event("close"))
    }
  }
  const fetch = async (input, init) => {
    const request = new Request(input, init)
    assert.equal(request.method, "GET")
    assert.equal(request.url, restUrl + "/v1/account/portfolio")
    assert.ok(row.portfolio)
    assert.equal(++reads, 1)
    return Response.json(row.portfolio)
  }
  const s = new PerpsSession({
    chainId: 137, wsUrl, restUrl, credentials, onClose: () => {}, fetch,
    builderAttribution: op === "builder_attribution" ? row.params : undefined,
  })
  try {
    await s.connect()
    assert.equal(s.closed, false)
    if (op === "connect") return "ready"
    if (op === "credentials") return [s.credentials.proxy, s.credentials.expiresAt].join(" ")
    if (op === "builder_attribution") return [s.builderAttribution.builderAddress, s.builderAttribution.feeRate].join(" ")
    if (op === "closed" || op === "close") {
      const before = s.closed
      await s.close()
      return op === "closed" ? [before, s.closed].join(" ") : String(closes)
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
    return [hash, ...fields].join(" ")
  } finally {
    await s.close()
    assert.equal(s.closed, true)
    assert.equal(closes, 1)
    assert.equal(calls, row.wire ? 3 : 2)
    assert.equal(reads, row.portfolio ? 1 : 0)
  }
}

for (const row of JSON.parse(readFileSync("fixtures/session_ws.json"))) {
  const result = await run(row, false)
  if (row.wire) await assert.rejects(() => run(row, true), e => e.name === "TransportError" && e.message === "Perps session unexpected response.")
  else assert.equal(result, row.expected)
  console.log(row.operation, result)
}
