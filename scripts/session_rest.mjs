// Differential checks are development tools. Never connect or use a key.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { session, restUrl, credentials, schemas, checkCommand } from "./perps_oracle.mjs"

for (const row of JSON.parse(readFileSync("fixtures/session_rest.json"))) {
  const op = row.operation
  const run = async fault => {
    let calls = 0, hash = "-"
    const s = session(async (input, init) => {
      const req = new Request(input, init)
      assert.equal(++calls, 1)
      assert.equal(req.method, row.method)
      assert.equal(req.url, restUrl + row.path)
      assert.equal(req.headers.get("polymarket-proxy"), credentials.proxy)
      assert.equal(req.headers.get("polymarket-secret"), credentials.secret)
      hash = checkCommand(await req.json(), row)
      if (fault === "schema") return Response.json({})
      if (fault === "api 422") return Response.json({ error: "refused" }, { status: 422 })
      if (fault === "daily limit") return Response.json({ error: "auto_cancel_daily_limit_reached" }, { status: 400 })
      if (fault === "rejected") return Response.json({ status: "err", error: "schedule_unavailable" })
      return Response.json(row.response)
    })
    try {
      const params = row.params
      if (op === "executeDeleteCommand") {
        assert.equal(params.responseSchema, "status")
        const result = await s.executeDeleteCommand({
          ...params, responseSchema: schemas.PerpsCancelAllOrdersResponseSchema.transform(x => x.status),
        })
        return [hash, result]
      }
      const result = await s[op](params)
      const value = op.startsWith("create") ? [result.chaseId ?? result.twapId, result.timestamp].join(" ") : "ok"
      return [hash, value]
    } catch (e) {
      if (e.name === "UserInputError" && !calls) return [hash, "invalid"]
      if (e.name === "UnexpectedResponseError") return [hash, "schema"]
      if (e.name === "AutoCancelDailyLimitError") return [hash, "daily limit"]
      if (e.name === "RequestRejectedError") return [hash, e.status === 200 ? "rejected" : "api " + e.status]
      throw e
    } finally {
      await s.close()
      assert.equal(calls, row.expected === "invalid" ? 0 : 1, op)
    }
  }
  const [hash, value] = await run()
  const cases = [value]
  for (const failure of row.failures) {
    const [retryHash, outcome] = await run(failure)
    assert.equal(retryHash, hash)
    cases.push(outcome)
  }
  console.log(op, hash, cases.join(" | "))
}
