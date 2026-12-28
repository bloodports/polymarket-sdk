// Compare first pages and actual resumed requests from createPublicClient.
import assert from "node:assert/strict"
import { checkpoint } from "./cursor_bridge.mjs"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const { createPublicClient } = await import(resolve(process.argv[2], ".compare/client_auth/clients.js"))
const fixtures = JSON.parse(readFileSync("fixtures/data.json"))
const cases = JSON.parse(readFileSync("fixtures/data_queries.json"))

globalThis.fetch = () => { throw new Error("external fetch forbidden") }
const now = Date.now
Date.now = () => 1711296000 * 1000

function target(route, params) {
  const url = new URL(route, "https://fixture.invalid")
  const escape = s => encodeURIComponent(s).replace(/[!'()*]/g, c =>
    "%" + c.charCodeAt(0).toString(16).toUpperCase())
  if (params) url.search = params.toString()
  for (const key of ["conditionId", "condition_id"]) {
    if (url.searchParams.has(key)) {
      url.searchParams.append("condition", url.searchParams.get(key))
      url.searchParams.delete(key)
    }
  }
  url.searchParams.sort()
  const items = [...url.searchParams].map(([k, v]) => escape(k) + "=" + escape(v))
  return url.pathname + (items.length ? "?" + items.join("&") : "")
}

for (const { operation: op, params, resume } of cases) {
  const { paging, response } = fixtures.find(r => r.operation === op)
  const requests = []
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    assert.equal(req.method, "GET")
    assert.equal(new URL(req.url).host, "data-api.polymarket.com")
    requests.push(target(req.url))
    const last = requests.length > 1 || params.asOf !== undefined
    return Response.json(last ? { ...response,
      pagination: { ...response.pagination, has_more: false, next_cursor: null } } : response)
  }
  const client = createPublicClient({ fetch })
  try {
    const action = client[op](params)
    const page = await (paging ? action.firstPage() : action)
    if (resume) {
      assert.ok(page.nextCursor)
      const last = await action.from(checkpoint(op, page.nextCursor)).firstPage()
      assert.equal(last.hasMore, false)
    }
    assert.equal(requests.length, resume ? 2 : 1)
    console.log(op, requests.join(" "))
  } catch (e) {
    if (e.name !== "UserInputError" || requests.length) throw e
    console.log(op, "invalid")
  } finally {
    await client.closeSubscriptions()
  }
}
Date.now = now
