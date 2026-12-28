// Check the public error path, including malformed and historical dates.
import assert from "node:assert/strict"
import {readFileSync} from "node:fs"
import {resolve} from "node:path"

const {createPublicClient} = await import(resolve(process.argv[2], ".compare/standalone/index.js"))
globalThis.fetch = () => { throw new Error("external fetch forbidden") }
const retryCases = JSON.parse(readFileSync("fixtures/retry_after.json", "utf8"))
for (const {now, header, seconds} of retryCases) {
  Date.now = () => Date.parse(now)
  let calls = 0
  const client = createPublicClient({
    fetch: async () => {
      calls++
      return Response.json({error: "limited"}, { status: 429, headers: { "Retry-After": header } })
    },
  })
  await assert.rejects(client.fetchMidpoint({assetId: "7"}, {retries: 0}), e => {
    assert.equal(e.name, "RateLimitError")
    assert.equal(e.retryAfter ?? null, seconds, header + " at " + now)
    return true
  })
  assert.equal(calls, 1)
}
console.log(`${retryCases.length} TypeScript Retry-After cases`)
