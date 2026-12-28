// Compare the real unified actions against a strict in-memory Gamma service.
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import assert from "node:assert/strict"

const fixtures = JSON.parse(readFileSync("fixtures/gamma.json"))
const project = {
  market: m => [m.id, m.metrics.volume, m.prices.oneDayPriceChange, m.trading.takerDelayMs,
    m.trading.feeSchedule.rate, m.rewards.clobRewards[0].rewardsDailyRate, m.instrument.index, m.tags[0].id],
  event: e => [e.id, e.metrics.openInterest, e.sports.bestLines[0].line, e.sports.teams[0].id,
    e.sports.sport.id, e.series[0].id, e.partners[0].partner.name],
  tag: t => [t.id, t.slug, t.activeEventsCount, t.templates[0].eventSlug],
  series: s => [s.id, s.title, s.volume, s.tags[0].id],
  links: r => [r.id, r.relatedTagId, r.rank],
  team: t => [t.id, t.name, t.ordering],
  sports: s => [s.id, s.sport, s.series],
  types: s => s.marketTypes,
  profile: p => [p.name, p.wallet, p.users[0].id],
  clarifications: c => [c.id, c.marketId, c.eventId, c.state],
}
for (const row of fixtures.cases) {
  const { operation: op, module, paging, payload } = row
  const actions = await import(resolve(process.argv[2], ".compare/gamma", module + ".js"))
  const invoke = async data => {
    let count = 0
    const get = async (target, options) => {
      count++
      const url = new URL(target, "https://fixture.invalid")
      const expected = new URL(row.target, url.origin)
      if (options.params) url.search = options.params.toString()
      url.searchParams.sort()
      expected.searchParams.sort()
      assert.equal(url.href, expected.href, op)
      return options.schema.parse(data)
    }
    const value = actions[op]({ gamma: { get } }, row.params)
    const result = await (paging ? value.firstPage() : value)
    assert.equal(count, 1)
    return result
  }
  const value = await invoke(fixtures.payloads[payload])
  const list = paging ? value.items : value
  const item = Array.isArray(list) ? list[0] : list
  const kind = { markets: "market", events: "event", seriesList: "series", tags: "tag" }[payload] ?? payload
  if (paging) assert.equal(value.hasMore, paging !== "offset")
  if (paging === "keyset") assert.equal(list.length, 1)
  const fields = paging === "search"
    ? [value.totalCount, item.events[0].id, item.tags[0].eventCount, item.profiles[0].name]
    : ["fetchMarketTags", "fetchEventTags"].includes(op)
      ? [item.id, item.slug]
      : project[kind](item)
  assert.equal(fields.join(" "), row.expected, op)
  await assert.rejects(() => invoke(null), error => error.name === "ZodError")
  if (process.argv.includes("--fields")) console.log(JSON.stringify({ operation: op, value: item }))
  else console.log(op, fields.join(" "))
}
