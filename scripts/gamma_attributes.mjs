// Check raw Gamma fields before the unified convenience views drop them.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const gamma = await import(resolve(process.argv[2], 'packages/bindings/dist/gamma/index.js'))
const fixture = JSON.parse(readFileSync('fixtures/gamma_attributes.json', 'utf8'))
for (const [name, field, size] of [['Market', 'markets', 158], ['Event', 'events', 113]]) {
  const schema = gamma['Gamma' + name + 'Schema']
  if (Object.keys(schema.shape).length !== size) throw new Error('Review Gamma' + name + 'Schema')
  const row = fixture[field][0]
  const parsed = schema.parse(row)
  const value = {}
  for (const key of Object.keys(row)) {
    if (!Object.hasOwn(parsed, key)) throw new Error('Unrecognized ' + name + '.' + key)
    value[key] = parsed[key]
  }
  console.log(JSON.stringify({ operation: name + 'Extra', value }))
}

// Keep the unfiltered market list independent of the normalized one.
const data = JSON.parse(readFileSync('fixtures/gamma_raw.json', 'utf8'))
for (const input of data.markets) {
  const m = gamma.GammaMarketSchema.parse(input)
  const value = {
    id: m.id,
    condition_id: m.conditionId,
    labels: m.outcomes,
    prices: m.outcomePrices,
    token_ids: m.clobTokenIds,
    position_ids: m.positionIds,
  }
  console.log(JSON.stringify({ operation: 'GammaMarket', value }))
}
const page = gamma.ListMarketsKeysetResponseSchema.parse(data)
console.log(JSON.stringify({ operation: 'GammaPage', value: {
  ids: page.items.map(m => m.id), next: page.nextCursor,
} }))
