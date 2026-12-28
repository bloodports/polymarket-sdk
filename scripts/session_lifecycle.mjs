// Script the browser WebSocket interface, retaining the pinned SDK's real lifecycle.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { PerpsSession, restUrl, wsUrl, credentials } from "./perps_oracle.mjs"

const channels = ["balances", "portfolio", "orders", "fills", "funding", "deposits", "withdrawals", "notifications", "tpsl"]

const stop = { ch: "tpsl::999", sq: 7, ts: 10, ets: 0, data: { oid: 88, st: "armed" } }

async function run(row) {
  let sends = 0, closes = 0, opened = 0
  globalThis.WebSocket = class Socket extends EventTarget {
    static OPEN = 1
    static CLOSED = 3
    constructor(url) {
      super()
      assert.equal(url, wsUrl)
      opened++
      queueMicrotask(() => { this.readyState = 1; this.dispatchEvent(new Event("open")) })
    }
    send(text) {
      const frame = JSON.parse(text), id = ++sends
      const emit = data => this.dispatchEvent(new MessageEvent("message", { data: JSON.stringify(data) }))
      if (id === 1) {
        const { proxy, secret } = credentials
        assert.deepEqual(frame, { id, req: "post", op: { type: "auth", args: { proxy, secret } } })
        emit({ id, data: row.auth ?? { status: "ok", pod: "unit" } })
      } else if (id === 2) {
        assert.deepEqual(frame, { id, req: "sub", chs: channels })
        for (const msg of row.frames ?? []) emit(msg)
        emit(stop)
        emit({ id, data: row.sub ?? [{ status: "ok" }] })
      } else {
        assert.equal(id, 3)
        assert.deepEqual(frame, { id, req: "sub", chs: ["builderFills"] })
        emit({ id, data: row.receipts })
      }
    }
    close() {
      closes++
      this.readyState = 3
      this.dispatchEvent(new Event("close"))
    }
  }
  const s = new PerpsSession({
    chainId: 137, wsUrl, restUrl, credentials, onClose: () => {},
    fetch: () => { throw Error("unexpected fetch") },
    builderAttribution: row.builder, includeBuilderFills: !!row.receipts,
  })
  let outcome
  try {
    if (!row.before) await s.connect()
    assert.equal(s.closed, false)
    if (row.operation === "connect") {
      const events = []
      const it = s[Symbol.asyncIterator]()
      for (;;) {
        const { value: e } = await it.next()
        if (e.channel === stop.ch) break
        if (e.type === "resync") events.push([e.reason, e.previousSequence ?? "-", e.sequence].join("/"))
        else events.push(e.type + "/" + e.sequence)
      }
      outcome = events.join(",") || "ready"
    } else if (row.operation === "credentials") {
      await s.close()
      assert.equal(s.credentials.secret, credentials.secret)
      outcome = s.credentials.proxy + " " + s.credentials.expiresAt
    } else if (row.operation === "builder_attribution") {
      const b = s.builderAttribution
      outcome = b ? b.builderAddress + " " + b.feeRate : "none"
    } else {
      await s.close()
      await s.close()
      outcome = row.operation === "closed" ? "false " + s.closed : "closed"
    }
  } catch (e) {
    if (e.name === "RequestRejectedError" && e.status === 200) outcome = "rejected"
    else if (e.name === "TransportError" && e.message.includes("unexpected response")) outcome = "schema"
    else throw e
  } finally {
    await s.close()
    assert.equal(s.closed, true)
    assert.equal(closes, opened)
  }
  return [outcome, sends, closes].join(" ")
}
for (const row of JSON.parse(readFileSync("fixtures/session_lifecycle.json"))) console.log(row.operation, await run(row))
