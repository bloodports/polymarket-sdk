// Exercise real client decoration, access transitions and environment forks.
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import assert from "node:assert/strict"

const load = name => import(resolve(process.argv[2], ".compare", name + ".js"))
const { createPublicClient } = await load("client_auth/clients")
const { authenticateWith } = await load("client_auth/workflow")
const { production, preproduction, forkEnvironmentConfig } = await load("extension_env/environments")
const paths = JSON.parse(readFileSync("docs/typescript-fields.json"))["base/extend"].result.split(" ")
const envPaths = paths.map(p => p.replace(/^environment\./, "")).filter((_, i) => paths[i].startsWith("environment."))
const leaves = envPaths.filter(k => !envPaths.some(p => p.startsWith(k + ".")))
const lookup = (o, k) => k.split(".").reduce((v, k) => v[k], o)
const envValue = (o, k) => {
  const value = lookup(o, k)
  if (k.endsWith(".headers")) return value ? [value["X-Group"], value["X-Fork"]].join("/") : "-"
  return String(value).toLowerCase().startsWith("0x") ? value.toLowerCase() : String(value)
}
function custom() {
  const first = { name: "test", contracts: { safeMultisendCallOnly: "0x" + "1".repeat(40) } }
  const next = { name: "custom", relayerMaxPolls: 17, relayerPollFrequencyMs: 312,
    walletDerivation: { proxyImplementation: "0x" + "2".repeat(40) } }
  for (const k of leaves.filter(k => k.endsWith(".headers"))) {
    const group = k.slice(0, -8)
    const a = group.split(".").reduce((o, field) => o[field] ??= {}, first)
    const b = group.split(".").reduce((o, field) => o[field] ??= {}, next)
    a.headers = { "X-Group": group, "X-Fork": "original" }
    b.headers = { "X-Fork": "inherited" }
  }
  return forkEnvironmentConfig(next, forkEnvironmentConfig(first))
}
const domains = { production, preproduction, custom: custom() }
const snapshot = env => Object.fromEntries(leaves.map(k => [k, envValue(env, k)]))
const expected = JSON.parse(readFileSync("fixtures/environments.json"))
const address = "0x" + "0".repeat(39) + "1"
const signer = { getAddress: async () => address, signTypedData: async () => { throw Error("unexpected signing") } }
const credentials = { key: "fixture", secret: "dGVzdC1zZWNyZXQ=", passphrase: "mock" }
const kinds = ["EOA", "POLY_PROXY", "GNOSIS_SAFE", "DEPOSIT_WALLET"]
Date.now = () => 1700000000000
globalThis.fetch = () => { throw Error("external fetch forbidden") }
function view(client, row, secure) {
  assert.deepEqual(snapshot(client.domain()), expected[row.environment])
  assert.equal(client.access(), secure ? "secure" : "public")
  assert.equal(client.isSecureClient(), secure)
  assert.equal(client.isPublicClient(), !secure)
  const type = secure ? "base/extend" : "base/endAuthentication"
  for (const k of inventory[type].result.split(" ")) {
    if (k.startsWith("environment.")) continue
    assert.ok(lookup(client, k) != null, k)
  }
  return [client.access(), client.supportsGasless, client.hasBuilderApiKey].join(" ")
}
const inventory = JSON.parse(readFileSync("docs/typescript-fields.json"))
async function run(row) {
  const environment = domains[row.environment]
  let calls = 0
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    const deleting = calls++ === 1
    assert.equal(req.method, deleting ? "DELETE" : "GET")
    assert.equal(req.url, environment.clob.rest + (deleting ? "/auth/api-key" : "/auth/api-keys"))
    assert.equal(req.headers.get("x-group"), environment.clob.headers?.["X-Group"] ?? null)
    assert.equal(req.headers.get("x-fork"), environment.clob.headers?.["X-Fork"] ?? null)
    assert.equal(req.headers.get("poly_api_key"), credentials.key)
    return Response.json(deleting ? "OK" : { apiKeys: [credentials.key] })
  }
  const apiKey = row.gateway === "public" ? undefined : {
    isBuilderKey: row.gateway === "builder", supportGasless: true, authorize: async () => ({}),
  }
  const c = createPublicClient({ environment, fetch, apiKey })
    .extend(c => ({ domain: () => c.environment }))
    .extend(c => ({ access: () => c.isPublicClient() ? "public" : "secure" }))
  const values = [row.environment, view(c, row, false)]
  if (row.wallet) {
    const s = await c.beginAuthentication({ wallet: row.wallet, credentials }, signer).then(authenticateWith(signer))
    assert.deepEqual(s.credentials, credentials)
    assert.equal(s.signer, signer)
    const account = s.account
    values.push(view(s, row, true), account.signer.toLowerCase(), account.wallet.toLowerCase(),
      kinds[account.walletType] ?? account.walletType, account.signerType)
    const returned = await s.endAuthentication()
    assert.throws(() => s.credentials)
    values.push(view(returned, row, false))
    await returned.closeSubscriptions()
  }
  assert.equal(calls, row.wallet ? 2 : 0)
  await c.closeSubscriptions()
  return values.join(" ")
}
for (const row of JSON.parse(readFileSync("fixtures/extensions.json"))) {
  const result = await run(row)
  if (row.expected) assert.equal(result, row.expected)
  console.log(row.operation, result)
}
