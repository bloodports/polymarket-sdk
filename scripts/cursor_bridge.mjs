// Optional checkpoint exchange for existing deterministic page fixtures.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"

const mode = process.argv.indexOf("--checkpoints")
const source = mode > 0 && process.argv[mode + 1]
const incoming = source ? JSON.parse(readFileSync(source)) : null

export function checkpoint(op, cursor) {
  if (mode < 0 || op === "listFills" || op === "listBuilderEarnings") return cursor
  if (incoming) {
    const [expected, other] = incoming.shift()
    assert.equal(op, expected)
    return other
  }
  console.log("checkpoint", op, cursor)
  return cursor
}

process.on("beforeExit", () => assert.equal(incoming?.length ?? 0, 0))
