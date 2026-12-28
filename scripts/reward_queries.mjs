import { readFileSync } from "node:fs"
import { replay } from "./clob_replay.mjs"

const { entries } = JSON.parse(readFileSync("fixtures/depth.json"))
const account = JSON.parse(readFileSync("fixtures/account.json"))
for (const row of JSON.parse(readFileSync("fixtures/reward_queries.json"))) {
  const sample = entries.find(r => r.operation === row.operation)
  const result = await replay(row, sample ?? account.find(r => r.operation === row.operation), !sample)
  console.log(row.operation, result)
}
