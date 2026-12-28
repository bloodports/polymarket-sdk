// Feed response failures through the public unified client, including
// the two independent HTTP requests behind a ticker.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const { createPublicClient } = await import(resolve(process.argv[2], ".compare/client_auth/clients.js"))
const scripts = JSON.parse(readFileSync("fixtures/perps_info.json"))
globalThis.fetch = () => { throw new Error("external fetch forbidden") }

function canonical(target) {
  const url = new URL(target, "https://api.perpetuals.polymarket.com")
  url.searchParams.sort()
  return url.href
}

async function run({ operation: op, body, status = 200, params }) {
  const base = scripts.find(s => s.operation === op)
  const visited = new Set()
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    const target = canonical(req.url)
    assert.ok(!visited.has(target), "unexpected retry")
    visited.add(target)
    if (params) return Response.json({ error: "invalid input reached transport" }, { status: 422 })
    const i = base.requests.findIndex(s => canonical(s.target) === target)
    assert.ok(i >= 0, target)
    const reference = base.requests[i]
    assert.equal(req.method, reference.body ? "POST" : "GET")
    if (reference.body) assert.deepEqual(await req.json(), JSON.parse(reference.body))
    return i ? Response.json(reference.response) : Response.json(body, { status })
  }
  const client = createPublicClient({ fetch })
  try {
    const action = client[op](params ?? base.params)
    await (op.startsWith("list") ? action.firstPage() : action)
    return "accepted"
  } catch (e) {
    if (e.name === "RequestRejectedError") return "api " + e.status
    if (e.name === "UserInputError" && !visited.size) return "invalid"
    if (e.name === "UnexpectedResponseError") return "schema"
    if (e.name === "InvariantError") return "invariant"
    throw e
  } finally {
    await client.closeSubscriptions()
    if (!params) assert.ok(visited.has(canonical(base.requests[0].target)))
  }
}
for (const row of JSON.parse(readFileSync("fixtures/perps_failures.json"))) {
  console.log(row.operation, await run(row))
}
