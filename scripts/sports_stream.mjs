// Exercise the official sports subscription binding, including both time keys.
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
const { SportsResultEventSchema } = await import(resolve(process.argv[2], "packages/bindings/dist/subscriptions/index.js"))
function check(raw) {
  const result = SportsResultEventSchema.safeParse(raw)
  if (!result.success) return "drop"
  const p = result.data.payload
  return [result.data.type, p.gameId, p.sportradarGameId, p.slug, p.leagueAbbreviation, p.homeTeam, p.awayTeam,
    p.status, p.live, p.ended, p.score, p.period, p.elapsed, p.turn,
    p.finishedAt ? Date.parse(p.finishedAt) : null].map(s => s ?? "-").join("|")
}
for (const row of JSON.parse(readFileSync("fixtures/sports_stream.json"))) console.log(row.operation, check(row.frame))
