// Exercise the real event waiter and the independent iterator for the same frame.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { schemas } from "./perps_oracle.mjs"
import { replay } from "./session_socket.mjs"

const encode = obj => JSON.stringify(obj, (_, v) => typeof v === "bigint" ? v.toString() : v)
for (const row of JSON.parse(readFileSync("fixtures/session_events.json"))) {
  const { operation, select, params } = row
  const { result, hash } = await replay(row, async s => {
    const schema = schemas.PerpsCommandAckSchema
    if (!select) {
      const ack = await s.executeCommand(params, schema)
      assert.equal(ack.status, "ok")
      return
    }
    const [ack, event] = await s.executeCommandWithEvent(params, schema, e => e.type === select)
    assert.equal(ack.status, "ok")
    const it = s[Symbol.asyncIterator]()
    for (let i = 0; i <= (row.prefix?.length ?? 0); i++) {
      const { value, done } = await it.next()
      assert.equal(done, false)
      if (value.type !== select) continue
      assert.deepEqual(value, event)
      return event
    }
    assert.fail("matched event was lost to the iterator")
  })
  assert.equal(hash, row.hash)
  if (process.argv.includes("--fields")) {
    if (result) console.log(encode({ operation, value: result }))
  } else console.log(operation, hash, "ok", result?.type ?? "ack")
}
