// Exercise a snapshot directly. Never place an order to obtain the snapshot.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const load = name => import(resolve(process.argv[2], ".compare/trading", name + ".js"))
const { createPublicClient } = await load("clients")
const { authenticateWith } = await load("workflow")
const address = "0x" + "0".repeat(39) + "1"
const creds = { key: "fixture", secret: "dGVzdC1zZWNyZXQ=", passphrase: "mock" }
const trade = JSON.parse(readFileSync("fixtures/settlement_record.json"))
const signer = { getAddress: async () => address, signTypedData: async () => { throw Error("unexpected signing") } }
globalThis.fetch = () => { throw Error("external fetch forbidden") }

async function run(row) {
  const pages = row.pages.slice()
  let now = 1700000000000
  Date.now = () => now
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    const url = new URL(req.url)
    assert.equal(url.origin, "https://clob.polymarket.com")
    assert.equal(req.method, "GET")
    if (url.pathname === "/auth/api-keys") return Response.json({ apiKeys: [creds.key] })
    assert.equal(url.pathname, "/data/trades")
    assert.equal(req.headers.get("poly_api_key"), creds.key)
    const id = url.searchParams.get("id")
    const index = pages.findIndex(p => p.id === id)
    assert.notEqual(index, -1, "unexpected trade poll " + id)
    const [page] = pages.splice(index, 1)
    if (!pages.length) now += 10
    if (page.body) return Response.json(page.body, { status: page.status ?? 200 })
    return Response.json({ next_cursor: "LTE=", count: page.items.length, limit: 10,
      data: page.items.map(fields => ({ ...trade, ...fields })) })
  }
  const client = createPublicClient({ fetch })
  const s = await client.beginAuthentication({ wallet: address, credentials: creds }, signer).then(authenticateWith(signer))
  try {
    const hashes = await s.waitForOrderFillSettlement(row.order, row.params)
    return ["ok", ...hashes].join(" ")
  } catch (e) {
    if (e.name === "TransactionFailedError") return "failed"
    if (e.name === "UserInputError") return "invalid"
    if (e.name === "UnexpectedResponseError" || e.name === "ZodError") return "schema"
    if (e.name === "RequestRejectedError") return "api " + e.status
    if (e.name === "TimeoutError") return "timeout " + e.message.split(": ").at(-1)
    throw e
  } finally {
    await s.closeSubscriptions()
    assert.equal(pages.length, row.scenario === "future status" ? 1 : 0)
  }
}

for (const row of JSON.parse(readFileSync("fixtures/settlement.json"))) {
  console.log(row.operation, await run(row))
}
