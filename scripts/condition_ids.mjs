// Exercise three different condition namespaces through the actual bindings.
import assert from "node:assert/strict"
import {readFileSync} from "node:fs"
import {resolve} from "node:path"

const bindings = part => import(resolve(process.argv[2], "packages/bindings/dist", part, "index.js"))
const {toConditionId, toComboConditionId} = await bindings("")
const {CanonicalMarketConditionIdSchema: market} = await bindings("data")
const {DirectionalEventIdSchema: event, DirectionalConditionIdSchema: directional} = await bindings("protocol")

function result(call, value) {
  try {
    return call(value)
  } catch (e) {
    if (e instanceof TypeError || e.name === "ZodError") return null
    throw e
  }
}

function inspect(value) {
  return {
    value, condition: result(toConditionId, value), market: result(market.parse, value),
    combo: result(toComboConditionId, value), event: result(event.parse, value),
    directional: result(directional.parse, value),
  }
}

const cases = JSON.parse(readFileSync("fixtures/condition_ids.json", "utf8"))
for (const row of cases) assert.deepEqual(inspect(row.value), row)
console.log(cases.length, "TypeScript condition ID cases")
