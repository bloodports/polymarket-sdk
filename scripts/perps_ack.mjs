// Validate saved replies against the published discriminated unions.
import {readFileSync} from "node:fs"
import {resolve} from "node:path"
import assert from "node:assert/strict"

const binding = await import(resolve(process.argv[2], "packages/bindings/dist/perps/index.js"))
const schemas = {
  command: binding.PerpsCommandAckSchema,
  post: binding.PerpsPostOrderAckSchema,
  cancel: binding.PerpsCancelOrderResultSchema,
}

function parse(row) {
  const result = schemas[row.kind].safeParse(row.reply)
  if (!result.success) return null
  const ack = result.data
  return [ack.status, ack.orderId?.toString() ?? "-", ack.clientOrderId ?? "-",
    ack.builder?.feeRate ?? "-", ack.error ?? "-"]
}

const cases = JSON.parse(readFileSync("fixtures/perps_ack.json"))
for (const row of cases) assert.deepEqual(parse(row), row.ts, JSON.stringify(row))
console.log(cases.length, "TypeScript perpetual acknowledgement checks")
