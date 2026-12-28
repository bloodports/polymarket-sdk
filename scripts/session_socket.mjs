// Script the browser WebSocket interface, retaining the pinned SDK's real lifecycle.
import assert from "node:assert/strict"
import { PerpsSession, restUrl, wsUrl, credentials, checkCommand } from "./perps_oracle.mjs"

const channels = ["balances", "portfolio", "orders", "fills", "funding", "deposits", "withdrawals", "notifications", "tpsl"]
export async function replay(row, fn, malformed = false) {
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
        for (const prior of row.prefix ?? []) emit(prior)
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
    builderAttribution: op === "builder_attribution" ? row.params : row.builder,
  })
  try {
    await s.connect()
    assert.equal(s.closed, false)
    const result = await fn(s, () => closes)
    return { result, hash }
  } finally {
    await s.close()
    assert.equal(s.closed, true)
    assert.equal(closes, 1)
    assert.equal(calls, row.wire ? 3 : 2)
    assert.equal(reads, row.portfolio ? 1 : 0)
  }
}
