// Iterate the pinned public client through a deterministic in-memory Gamma.
import assert from "node:assert/strict"
import { resolve } from "node:path"
import { readFileSync } from "node:fs"
const { createPublicClient } = await import(resolve(process.argv[2], ".compare/standalone/index.js"))
globalThis.fetch = () => { throw Error("offline") }
const address = "0x" + "1".repeat(40)
const routes = {
  listTags: "/tags", listSeries: "/series", listTeams: "/teams",
  listMarketClarifications: "/market-clarifications",
  listCommentsByUserAddress: "/comments/user_address/" + address,
  search: "/public-search",
}
for (const row of JSON.parse(readFileSync("fixtures/discovery_walks.json"))) {
  const op = row.operation
  const search = op === "search"
  const params = { pageSize: 2 }
  if (search) params.q = "sport"
  if (op === "listCommentsByUserAddress") params.address = address
  let calls = 0
  const client = createPublicClient({ fetch: async input => {
    const req = new Request(input), url = new URL(req.url)
    assert.equal(req.method, "GET")
    assert.equal(url.origin + url.pathname, "https://gamma-api.polymarket.com" + routes[op])
    assert.deepEqual(Object.fromEntries(url.searchParams), search
      ? { q: "sport", limit_per_type: "2", page: String(calls + 1) }
      : { limit: "2", offset: String(2 * calls) })
    assert.ok(calls <= row.repeat)
    return Response.json(calls++ < row.repeat ? row.first : row.tail)
  } })
  let n = 0, last = "-", end = row.limit === 0 ? "skipped" : "complete"
  // TypeScript exposes an async page iterator. Stop on the first extra
  // item, matching the public Python paginator's bounded-drain convention.
  if (row.limit !== 0) {
    outer: for await (const page of client[op](params, { retries: 0 })) {
      if (page.limitReached) end = "depth"
      for (const value of (search ? [page.items] : page.items)) {
        if (row.limit === n) {
          if (!page.limitReached) end = "items"
          break outer
        }
        n++
        last = search ? [value.events.length, value.tags.length, value.profiles.length].join("/") : value.id
      }
    }
  }
  const out = [calls, n, last, end].join(" ")
  assert.equal(out, row.out)
  console.log(op, out)
}
