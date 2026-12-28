// Compare combo positions, activity and builder trades from createPublicClient.
import assert from "node:assert/strict"
import { checkpoint } from "./cursor_bridge.mjs"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const { createPublicClient } = await import(resolve(process.argv[2], ".compare/client_auth/clients.js"))
const fixtures = JSON.parse(readFileSync("fixtures/community.json"))
const cases = JSON.parse(readFileSync("fixtures/portfolio_queries.json"))

globalThis.fetch = () => { throw new Error("external fetch forbidden") }

function target(route) {
  const url = new URL(route, "https://fixture.invalid")
  const escape = s => encodeURIComponent(s).replace(/[!'()*]/g, c =>
    "%" + c.charCodeAt(0).toString(16).toUpperCase())
  url.searchParams.sort()
  const items = [...url.searchParams].map(([k, v]) => escape(k) + "=" + escape(v))
  return url.pathname + (items.length ? "?" + items.join("&") : "")
}

for (const { operation: op, params, resume, status = 200, body } of cases) {
  const { api, response } = fixtures.find(r => r.operation === op)
  const requests = []
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    assert.equal(req.method, "GET")
    assert.equal(new URL(req.url).host, api === "clob" ? "clob.polymarket.com" : "data-api.polymarket.com")
    requests.push(target(req.url))
    assert.ok(requests.length <= (resume ? 2 : 1))
    if (body !== undefined) return Response.json(body, { status })
    if (!resume || requests.length === 2) return Response.json(response)
    if (api === "clob") return Response.json({ ...response, next_cursor: "new+" })
    return Response.json({ ...response, pagination: {
      ...response.pagination, limit: 2, has_more: true, next_cursor: "new+" } })
  }
  const client = createPublicClient({ fetch })
  try {
    const action = client[op](params)
    const page = await action.firstPage()
    if (resume) {
      assert.equal(page.nextCursor, "new+")
      const last = await action.from(checkpoint(op, page.nextCursor)).firstPage()
      assert.equal(last.hasMore, false)
    }
    assert.equal(requests.length, resume ? 2 : 1)
    console.log(op, requests.join(" "))
  } catch (e) {
    if (e.name === "RequestRejectedError") console.log(op, "api", e.status)
    else if (e.name === "UnexpectedResponseError") console.log(op, "schema")
    else if (e.name === "UserInputError" && !requests.length) console.log(op, "invalid")
    else if (e instanceof TypeError && e.message.startsWith("Expected a 32-byte") && !requests.length) console.log(op, "invalid")
    else throw e
  } finally {
    await client.closeSubscriptions()
  }
}
