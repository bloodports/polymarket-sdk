// Check the common envelope against the exact Python sample stream.
import assert from "node:assert/strict"
import {readFileSync} from "node:fs"
import {resolve} from "node:path"

const {UserRewardsEarningsPageSchema} = await import(resolve(process.argv[2], "packages/bindings/dist/clob/index.js"))
const cases = JSON.parse(readFileSync(0, "utf8"))
assert.equal(cases.length, 11)
for (const sample of cases) {
  const page = UserRewardsEarningsPageSchema.parse(sample)
  assert.deepEqual(page, {data: [], count: 0, limit: 100, nextCursor: sample.next_cursor})
}
console.log("11 earnings pages | TS omits total_count | Python retains unbounded signed counts")
