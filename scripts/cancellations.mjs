import { readFileSync } from "node:fs"
import { replay } from "./clob_replay.mjs"

const samples = JSON.parse(readFileSync("fixtures/account.json"))
for (const row of JSON.parse(readFileSync("fixtures/cancellations.json"))) {
  if (row.repeat) row.params.orderIds = Array(row.repeat).fill(row.params.orderIds[0])
  const sample = samples.find(r => r.operation === row.operation)
  console.log(row.operation, await replay(row, sample, true))
}
