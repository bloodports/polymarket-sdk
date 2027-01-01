// Run in an isolated, pinned checkout with tsx resolving the workspace source.
import { resolve } from "node:path"
import { readFileSync } from "node:fs"
import { strict as assert } from "node:assert"

const moduleAt = path => import(resolve("packages/client/src", path))
const { getTickTable, isValidPrice, nextTick, prevTick, roundToValidPrice } = await moduleAt("tick-table.ts")
const { validatePriceOnTickTable } = await moduleAt("actions/orders/context.ts")
const { TickTableSchema } = await import(resolve("packages/bindings/src/tick-table.ts"))
const { UserInputError } = await moduleAt("errors.ts")
const input = JSON.parse(readFileSync(process.argv[2], "utf8"))
for (const {table: name, price} of input.cases) {
  const tickTable = input.tables[name]
  const tickSize = tickTable.ranges[0].increment
  const table = getTickTable({tickSize, tickTable: name.startsWith("flat_") ? null : tickTable})
  const valid = isValidPrice(price, table)
  const check = () => validatePriceOnTickTable(Number(price), table)
  if (valid) check()
  else assert.throws(check, UserInputError)
  console.log([valid, prevTick(price, table), nextTick(price, table),
               roundToValidPrice(price, table, "BUY"), roundToValidPrice(price, table, "SELL")]
              .map(value => value ?? "-").join(" "))
}
for (const table of input.invalid) {
  assert.equal(TickTableSchema.safeParse(table).success, false)
  console.log("schema")
}
