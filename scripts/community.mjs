// Public comment, builder and combo discovery. No wallet or remote services.
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import assert from "node:assert/strict"

const comment = c => [c.id, c.body, c.profile.name, c.profile.positions[0].positionSize, c.reactionCount]
const project = {
  listComments: comment, listCommentsByUserAddress: comment, fetchCommentsById: comment,
  listBuilderTrades: t => [t.id, t.assetId, t.size, t.sizeUsdc, t.feeUsdc, Date.parse(t.matchedAt) / 1000],
  listComboMarkets: m => [m.id, m.outcomes.yes.price, m.outcomes.no.price, m.volume],
  listComboActivity: a => [a.id, a.conditionId, a.positionId, a.blockNumber, a.payout],
  listComboPositions: p => [p.conditionId, p.positionId, p.currentSize, p.entryFeesUsdc, p.status],
}

function canonical(url, data) {
  if (data) {
    for (const key of ["conditionId", "condition_id"]) {
      if (url.searchParams.has(key)) {
        url.searchParams.append("condition", url.searchParams.get(key))
        url.searchParams.delete(key)
      }
    }
  }
  url.searchParams.sort()
  return url.href
}
for (const row of JSON.parse(readFileSync("fixtures/community.json"))) {
  const { operation: op, module, api, page } = row
  const actions = await import(resolve(process.argv[2], ".compare/community", module + ".js"))
  const invoke = async payload => {
    let count = 0
    const get = async (target, options) => {
      count++
      const url = new URL(target, "https://fixture.invalid")
      if (options.params) url.search = options.params.toString()
      const wanted = new URL(row.target, url.origin)
      assert.equal(canonical(url, api === "data"), canonical(wanted, api === "data"), op)
      return options.schema.parse(payload)
    }
    const value = actions[op]({ [api]: { get } }, row.params)
    const result = await (page === "single" ? value : value.firstPage())
    assert.equal(count, 1)
    if (page === "single") return result[0]
    assert.equal(result.hasMore, row.next)
    assert.equal(result.nextCursor !== undefined, row.next)
    return result.items[0]
  }
  const item = await invoke(row.response)
  const fields = project[op](item).join(" ")
  assert.equal(fields, row.expected, op)
  await assert.rejects(() => invoke(false), error => error.name === "ZodError")
  if (process.argv.includes("--fields")) {
    if (api === "gamma" || api === "rfq") console.log(JSON.stringify({ operation: op, value: item }))
  } else console.log(op, fields)
}
