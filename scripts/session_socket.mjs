// Script the browser WebSocket interface, retaining the pinned SDK's real lifecycle.
import assert from "node:assert/strict"
import { PerpsSession, restUrl, wsUrl, credentials, checkCommand } from "./perps_oracle.mjs"

const channels = ["balances", "portfolio", "orders", "fills", "funding", "deposits", "withdrawals", "notifications", "tpsl"]
export async function replay(row, fn, malformed = false) {
  const op = row.operation
  const attempts = row.attempts ?? (row.wire ? [row] : [])
  const hashes = []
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
        const step = attempts[id - 3]
        assert.ok(step, "unexpected signed command")
        assert.equal(frame.id, id)
        assert.equal(frame.req, "post")
        hash = checkCommand(frame, { wire: step.wire, params: row.params })
        if (step.hash) assert.equal(hash, step.hash)
        hashes.push(hash)
        for (const prior of row.prefix ?? []) emit(prior)
        if (row.event && row.before) emit(row.event)
        emit({ id, data: malformed ? {} : step.response })
        if (row.event && !row.before) emit(row.event)
        row.onReply?.(hashes.length)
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
    return { result, hash, hashes }
  } finally {
    await s.close()
    assert.equal(s.closed, true)
    assert.equal(closes, 1)
    assert.equal(calls, 2 + attempts.length)
    assert.equal(reads, row.portfolio ? 1 : 0)
  }
}
