// A single wire shape narrows to multiple public activity variants.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const { createPublicClient } = await import(resolve(process.argv[2], ".compare/client_auth/clients.js"))
globalThis.fetch = () => { throw new Error("external fetch forbidden") }
const pagination = { limit: 100, offset: 0, has_more: false, next_cursor: null }

function project(v) {
  return [v.type, v.conditionId ?? v.eventId, v.positionId ?? v.assetId,
    v.side, v.price, v.shares, v.amount, v.isCombo].map(x => x ?? "-").join(" ")
}

for (const { operation: op, body } of JSON.parse(readFileSync("fixtures/activity.json"))) {
  let calls = 0
  const fetch = async input => {
    assert.equal(++calls, 1)
    assert.equal(new URL(input.url).pathname, "/v2/activity")
    return Response.json({ data: [body], pagination })
  }
  const client = createPublicClient({ fetch })
  try {
    const page = await client[op]({ user: body.proxy_wallet }).firstPage()
    console.log(op, project(page.items[0]))
  } catch (e) {
    if (e.name !== "UnexpectedResponseError") throw e
    console.log(op, "schema")
  } finally {
    await client.closeSubscriptions()
    assert.equal(calls, 1)
  }
}
