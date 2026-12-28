// Compare both built modules, including enum member names. TypeScript emits
// reverse lookups for numeric enums. Check them before excluding duplicates.
import assert from "node:assert/strict"
import {readFileSync} from "node:fs"
import {resolve} from "node:path"

const read = path => JSON.parse(readFileSync(path, "utf8"))
const inventory = read("docs/typescript-exports.json")
const expected = read("fixtures/values.json")
const visited = new Set()
for (const [scope, file] of [[".", "index.js"], ["./actions", "actions/index.js"]]) {
  const pkg = await import(resolve(process.argv[2], ".compare/standalone", file))
  for (const name of inventory[scope].values.split(" ")) {
    if (name === "production") {
      assert.deepEqual(pkg[name], read("fixtures/production.json"))
      continue
    }
    if (name === "GaslessTransactionMetadataSchema") {
      for (const {text, repeat, accepted} of read("fixtures/gasless_metadata.json")) {
        assert.equal(pkg[name].safeParse(text.repeat(repeat)).success, accepted, name)
      }
      continue
    }
    const values = pkg[name]
    const direct = {}
    for (const [key, value] of Object.entries(values)) {
      if (/^\d+$/.test(key)) {
        assert.equal(values[value], Number(key), name + " numeric reverse mapping")
      } else {
        assert.ok(typeof value === "string" || Number.isSafeInteger(value), name + "." + key)
        direct[key] = value
      }
    }
    assert.deepEqual(direct, expected[name], scope + "/" + name)
    visited.add(name)
  }
}
assert.deepEqual([...visited].sort(), Object.keys(expected).sort())
const count = Object.values(expected).reduce((n, v) => n + Object.keys(v).length, 0)
console.log(count, "TypeScript values across", visited.size, "enum families")
