// Simulate demand changes on the official multiplexed public perps socket.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
const { PerpsSubscriptionManager } = await import(resolve(process.argv[2], ".compare/perps_stream/subscription.js"))
let active, trace
globalThis.WebSocket = class extends EventTarget {
  static OPEN = 1
  static CLOSING = 2
  static CLOSED = 3
  readyState = 0
  constructor(url) {
    super()
    assert.equal(url, "wss://perps.invalid")
    active++
    queueMicrotask(() => { this.readyState = 1; this.dispatchEvent(new Event("open")) })
  }
  send(data) { trace.push(JSON.parse(data)) }
  close() {
    active--
    this.readyState = 3
    this.dispatchEvent(new Event("close"))
  }
}
async function check({ steps }) {
  trace = []
  active = 0
  const manager = new PerpsSubscriptionManager({ url: "wss://perps.invalid" })
  const live = []
  try {
    for (const step of steps) {
      if (step.startsWith("-")) await live[Number(step.slice(1))].close()
      else {
        const [topic, id] = step.split(":")
        live.push(await manager.subscribe({
          topic: "perps." + topic,
          instrumentId: id === undefined ? undefined : Number(id),
          interval: topic === "candles" ? "1m" : undefined,
        }))
      }
      assert.equal(active, 1)
    }
  } finally { await manager.close() }
  assert.equal(active, 0)
  return JSON.stringify(trace)
}
for (const row of JSON.parse(readFileSync("fixtures/perps_stream.json"))) console.log(row.operation, await check(row))
