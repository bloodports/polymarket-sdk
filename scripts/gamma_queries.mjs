// Compare the URL parameters produced by the real actions, including
// cursors returned by the first page. Never contact an upstream service.
import assert from "node:assert/strict"
import { checkpoint } from "./cursor_bridge.mjs"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const fixtures = JSON.parse(readFileSync("fixtures/gamma.json"))
const cases = JSON.parse(readFileSync("fixtures/gamma_queries.json"))

function target(route, params) {
  const url = new URL(route, "https://fixture.invalid")
  const escape = s => encodeURIComponent(s).replace(/[!'()*]/g, c =>
    "%" + c.charCodeAt(0).toString(16).toUpperCase())
  if (params) url.search = params.toString()
  url.searchParams.sort()
  const items = [...url.searchParams].map(([k, v]) => escape(k) + "=" + escape(v))
  return url.pathname + (items.length ? "?" + items.join("&") : "")
}

for (const row of cases) {
  const { operation: op, params, resume, payload } = row
  const fixture = fixtures.cases.find(x => x.operation === op)
  const paging = fixture?.paging ?? row.paging
  const suite = fixture ? "gamma" : "community"
  const endpoint = op === "listComboMarkets" ? "rfq" : "gamma"
  const module = fixture?.module ?? (endpoint === "rfq" ? "markets" : "comments")
  const actions = await import(resolve(process.argv[2], ".compare", suite, module + ".js"))
  const requests = []
  const get = async (route, options) => {
    requests.push(target(route, options.params))
    const sample = fixtures.payloads[payload]
    const body = row.first ?? (paging === "offset" ? Array(params.pageSize).fill(sample[0]) : sample)
    if (requests.length > 1) {
      const last = paging === "keyset" ? { [payload]: [] } : paging === "search" ? {} : []
      return options.schema.parse(last)
    }
    return options.schema.parse(body)
  }
  try {
    const action = actions[op]({ [endpoint]: { get } }, params)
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
  }
}
