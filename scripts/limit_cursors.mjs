// Ask the real client for a capped page, and attempt a local resume.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
const { createPublicClient, PaginationLimitError } = await import(resolve(process.argv[2], ".compare/standalone/index.js"))
globalThis.fetch = () => { throw Error("offline") }
const address = "0x" + "1".repeat(40)
for (const row of JSON.parse(readFileSync("fixtures/limit_cursors.json"))) {
  const thread = row.operation === "listComments", search = row.operation === "search"
  const params = thread ? { parentEntityType: "Event", parentEntityId: "7", holdersOnly: true }
    : search ? { q: "sport" } : { address }
  const route = thread ? "/comments" : search ? "/public-search" : "/comments/user_address/" + address
  let calls = 0
  const client = createPublicClient({ fetch: async input => {
    const req = new Request(input), url = new URL(req.url)
    assert.equal(req.method, "GET")
    assert.equal(url.origin + url.pathname, "https://gamma-api.polymarket.com" + route)
    assert.deepEqual(Object.fromEntries(url.searchParams), search
      ? { q: "sport", limit_per_type: String(row.size), page: String(calls + 1) }
      : { limit: String(row.size), offset: String(calls * row.size),
        ...thread && { parent_entity_type: "Event", parent_entity_id: "7", holders_only: "true" } })
    assert.ok(++calls <= row.pages)
    return Response.json(row.response)
  } })
  const walk = client[row.operation]({ ...params, pageSize: row.size }, { retries: 0 })
  let last
  for await (const page of walk) {
    assert.equal(page.hasMore, true)
    assert.equal(page.limitReached, calls === row.pages)
    last = page
  }
  assert.equal(calls, row.pages)
  assert.equal(last.nextCursor, row.ts)
  await assert.rejects(() => walk.from(last.nextCursor).firstPage(), PaginationLimitError)
  assert.equal(calls, row.pages)
  console.log("TypeScript depth cursor", row.operation, calls)
}
