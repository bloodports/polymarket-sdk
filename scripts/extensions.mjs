// Client decorators are specific to the TypeScript SDK.
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import assert from "node:assert/strict"

const { createPublicClient } = await import(resolve(process.argv[2], ".compare/client_auth/clients.js"))
const { production, preproduction } = await import(resolve(process.argv[2], ".compare/extension_env/environments.js"))
const domains = { production, preproduction }
for (const row of JSON.parse(readFileSync("fixtures/extensions.json"))) {
  const c = createPublicClient({ environment: domains[row.environment], fetch: () => { throw Error("offline") } })
    .extend(c => ({ domain: () => [c.environment.name, c.environment.chainId] }))
    .extend(c => ({ access: () => c.isPublicClient() ? "public" : "secure" }))
  const result = [...c.domain(), c.access()].join(" ")
  assert.equal(result, row.expected)
  console.log(row.operation, result)
  await c.closeSubscriptions()
}
