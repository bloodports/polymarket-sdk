// Compare signed command bytes, status, ordering and per-item refusal codes.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { replay } from "./session_socket.mjs"

const model = process.argv.includes("--fields")
for (const row of JSON.parse(readFileSync("fixtures/session_risk.json"))) {
  const { operation } = row
  const { result, hash } = await replay(row, async s => {
    try {
      return await s[operation](row.params)
    } catch (e) {
      if (e.name === "UserInputError") return "invalid"
      if (e.name === "RequestRejectedError") return "rejected"
      if (e.name === "UnexpectedResponseError" ||
          e.name === "TransportError" && e.message === "Perps session unexpected response.") return "schema"
      throw e
    }
  })
  if (row.hash) assert.equal(hash, row.hash)
  const items = typeof result === "object" ? [result].flat() : []
  if (model) {
    if (row.compareFields) {
      assert.ok(items.length)
      for (const value of items) console.log(JSON.stringify({ operation, value }))
    }
  } else {
    const values = items.map(v => v.status === "ok"
      ? [v.status, v.instrumentId, v.leverage, v.crossMargin].join(" ")
      : [v.status, v.instrumentId, v.error].join(" "))
    console.log(operation, hash ?? "-", items.length ? values.join(" | ") : result ?? "ok")
  }
}
