// Compare the binding cursor with the actual continuation of the public
// TypeScript paginator. The mock fetch only returns our own sample.
import assert from "node:assert/strict"
import {readFileSync} from "node:fs"
import {resolve} from "node:path"

const {ListPerpsBuilderEarningsResponseSchema} = await import(resolve(process.argv[2], "packages/bindings/dist/perps/index.js"))
const {PerpsSession} = await import(resolve(process.argv[2], ".compare/session_pages/session.js"))
const cases = JSON.parse(readFileSync(0, "utf8"))
assert.equal(cases.length, 10)
for (const sample of cases) {
  const valid = sample.cursor === undefined || sample.cursor === "A/B="
  const binding = ListPerpsBuilderEarningsResponseSchema.safeParse(sample)
  assert.equal(binding.success, valid)
  if (valid) assert.equal(binding.data.cursor, sample.cursor)
  const credentials = {proxy: "0x" + "11".repeat(20), secret: "stub", privateKey: "unused", expiresAt: 4102444800000}
  const session = new PerpsSession({
    credentials, chainId: 137, onClose: () => {}, restUrl: "https://fixture.invalid",
    wsUrl: "wss://fixture.invalid", fetch: async () => Response.json(sample),
  })
  try {
    const result = session.listBuilderEarnings().firstPage()
    if (!valid || (sample.more && !sample.cursor)) {
      await assert.rejects(result, {name: "UnexpectedResponseError"})
    } else {
      const page = await result
      assert.equal(page.hasMore, sample.more)
      assert.equal(page.nextCursor, sample.more ? sample.cursor : undefined)
    }
  } finally {
    await session.close()
  }
}
console.log("10 builder earnings pages | terminal cursor kept by Python and omitted by the TS paginator")
