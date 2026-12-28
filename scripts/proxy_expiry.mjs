// Feed the original JSON numeric token to the official parser. Parsing the
// fixtures before preserving wire text would already lose nanoseconds.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {resolve} from 'node:path'

const {PerpsProxyKeySchema} = await import(resolve(process.argv[2], 'packages/bindings/dist/perps/index.js'))
const cases = JSON.parse(readFileSync('fixtures/proxy_expiry.json'))
for (const row of cases) {
  const expiry = JSON.parse(row.wire)
  const result = PerpsProxyKeySchema.safeParse({ proxy: '0x' + '01'.repeat(20), expiry })
  assert.equal(result.success ? result.data.expiresAt : null, row.ts, row.wire)
}
console.log(cases.length, 'TypeScript proxy expiry checks')
