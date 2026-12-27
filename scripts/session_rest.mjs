// Differential checks are development tools. Never connect or use a key.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { session, restUrl, credentials, schemas, checkCommand } from "./perps_oracle.mjs"

for (const row of JSON.parse(readFileSync("fixtures/session_rest.json"))) {
  const op = row.operation
  const run = async malformed => {
    let calls = 0, hash
    const s = session(async (input, init) => {
      const req = new Request(input, init)
      assert.equal(++calls, 1)
      assert.equal(req.method, row.method)
      assert.equal(req.url, restUrl + row.path)
      assert.equal(req.headers.get("polymarket-proxy"), credentials.proxy)
      assert.equal(req.headers.get("polymarket-secret"), credentials.secret)
      hash = checkCommand(await req.json(), row)
      return Response.json(malformed ? {} : row.response)
    })
    try {
      const result = await s[op](op === "executeDeleteCommand" ? {
        path: row.path, op: ["cancelAll", []], responseSchema: schemas.PerpsCancelAllOrdersResponseSchema,
      } : row.params)
      const value = op.startsWith("create") ? [result.chaseId ?? result.twapId, result.timestamp].join(" ") : "ok"
      assert.equal(value, row.expected, op)
      return [hash, value]
    } finally {
      await s.close()
      assert.equal(calls, 1)
    }
  }
  const [hash, value] = await run(false)
  await assert.rejects(() => run(true), error => error.name === "UnexpectedResponseError")
  console.log(op, hash, value)
}
