// The experimental predictions accessor is not a named action. Exercise its
// actual ServiceClient against a single injectable, synthetic Fetch response.
import assert from "node:assert/strict"
import { resolve } from "node:path"
import { readFileSync } from "node:fs"
const load = name => import(resolve(process.argv[2], ".compare", name + ".js"))
const { createPublicClient } = await load("client_auth/clients")
const { forkEnvironmentConfig } = await load("extension_env/environments")
globalThis.fetch = () => { throw Error("offline") }
const environment = forkEnvironmentConfig({
  name: "fixture",
  predictions: { rest: "https://fixture.invalid/ui/", headers: { "X-Scope": "base" } },
})
const project = async (mode, value) => {
  switch (mode) {
    case "empty": assert.equal(value, undefined); return "empty"
    case "text": return value
    case "arrayBuffer": return String(new Uint8Array(value))
    case "blob": return value.type + ":" + String(new Uint8Array(await value.arrayBuffer()))
    case "raw": return value.status + ":" + await value.text()
    case "json": return JSON.stringify(value)
    default: throw Error(mode)
  }
}
for (const row of JSON.parse(readFileSync("fixtures/predictions.json"))) {
  const calls = []
  const predictions = createPublicClient({
    environment,
    fetch: async input => {
      const req = new Request(input)
      assert.match(req.headers.get("polymarket_client"), /^@polymarket\/client@/)
      assert.equal(req.headers.get("x-scope"), "case")
      assert.equal(req.headers.get("poly_api_key"), null)
      const content = req.headers.get("content-type") ?? "-"
      calls.push([req.method, req.url, content, await req.text() || "-"].join(" "))
      return new Response(row.status === 204 ? null : row.reply, {
        status: row.status, headers: { "content-type": "application/json", "retry-after": "2" },
      })
    },
  }).predictions
  const opts = { headers: { "x-scope": "case" }, responseType: row.mode }
  if (row.method === "GET" || row.method === "DELETE") {
    opts.params = new URLSearchParams([["id","a +~*"], ["id","é"]])
  }
  if (row.method === "GET") opts.retries = 0
  if (row.json !== undefined) opts.json = JSON.parse(row.json)
  const method = row.method === "DELETE" ? "del" : row.method.toLowerCase()
  let out
  try {
    out = await project(row.mode, await predictions[method]("/v1/example", opts))
  } catch (e) {
    if (e.name === "UnexpectedResponseError") out = "schema"
    else if (e.name === "RateLimitError") out = "limit:" + e.retryAfter
    else if (e.name === "RequestRejectedError") out = ["rejected", e.status, e.code].join(":")
    else throw e
  }
  assert.equal(out, row.out)
  assert.equal(calls.length, 1)
  console.log(calls[0], row.mode, out)
}
