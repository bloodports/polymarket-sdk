// Only replace random key generation. Address derivation and the SDK's real
// input validation, EIP-712 payloads and transport encoders stay intact.
import assert from "node:assert/strict"
import { createRequire } from "node:module"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import { pathToFileURL } from "node:url"

const client = resolve(process.argv[2], "packages/client")
const require = createRequire(resolve(client, "package.json"))
const { build } = createRequire(require.resolve("tsup"))("esbuild")
const TypedData = require("ox/TypedData")
const outfile = resolve(client, ".compare/offline-owner.mjs")
await build({
  stdin: { resolveDir: client, contents: [
    "export { createPublicClient } from './src/clients'",
    "export { authenticateWith } from './src/workflow'",
  ].join("\n") },
  platform: "node", format: "esm", packages: "external", bundle: true, outfile,
  plugins: [{
    name: "fixture-proxy",
    setup(builder) {
      builder.onResolve({ filter: /^ox\/Secp256k1$/ }, args =>
        args.importer === resolve(client, "src/actions/perps.ts") ? { path: args.path, namespace: "fixture" } : undefined)
      builder.onLoad({ filter: /.*/, namespace: "fixture" }, () => ({
        resolveDir: client,
        contents: "export { getPublicKey } from 'ox/Secp256k1'; export const randomPrivateKey = () => globalThis.fixtureKey()",
      }))
    },
  }],
})
const { createPublicClient, authenticateWith } = await import(pathToFileURL(outfile))
const address = "0x" + "0".repeat(39) + "1"
const proxy = "0x1a642f0e3c3af545e7acbd38b07251b3990914f1"
const secret = "stub only"
const creds = { key: "fixture", secret: "dGVzdC1zZWNyZXQ=", passphrase: "mock" }
const root = "https://api.perpetuals.polymarket.com"
const signature = "0x" + "ab".repeat(64) + "1b"
Date.now = () => 1700000000000
globalThis.fixtureKey = () => "0x" + "01".repeat(32)
globalThis.crypto.getRandomValues = arr => arr.fill(42)
globalThis.fetch = () => { throw new Error("external fetch forbidden") }

const channels = ["balances","portfolio","orders","fills","funding","deposits","withdrawals","notifications","tpsl"]
async function run(row) {
  const steps = row.steps.slice()
  let calls = 0, closed = 0, signed
  const signer = {
    getAddress: async () => address,
    signTypedData: async t => {
      assert.equal(signed, undefined)
      signed = TypedData.getSignPayload(t)
      assert.equal(TypedData.getSignPayload(JSON.parse(row.typed)), signed)
      return signature
    },
  }
  globalThis.WebSocket = class Socket extends EventTarget {
    static OPEN = 1
    static CLOSED = 3
    constructor(url) {
      super()
      assert.equal(url, "wss://ws.perpetuals.polymarket.com/v1/ws")
      queueMicrotask(() => { this.readyState = 1; this.dispatchEvent(new Event("open")) })
    }
    send(text) {
      const frame = JSON.parse(text), id = ++calls
      if (id === 1) assert.deepEqual(frame, { id, req: "post", op: { type: "auth", args: { proxy, secret } } })
      else {
        assert.ok(id === 2 || id === 3 && row.params.includeBuilderFills)
        assert.deepEqual(frame, { id, req: "sub", chs: id === 2 ? channels : ["builderFills"] })
      }
      const data = id === 1 ? { status: "ok" } : [{ status: "ok" }]
      this.dispatchEvent(new MessageEvent("message", { data: JSON.stringify({ id, data }) }))
    }
    close() {
      closed++
      this.readyState = 3
      this.dispatchEvent(new Event("close"))
    }
  }
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    if (req.url === "https://clob.polymarket.com/auth/api-keys") return Response.json({ apiKeys: [creds.key] })
    const step = steps.shift()
    assert.equal(req.method, step.method)
    assert.equal(req.url, root + step.path)
    if (req.method === "GET") {
      assert.equal(req.headers.get("polymarket-proxy"), proxy)
      assert.equal(req.headers.get("polymarket-secret"), secret)
    } else {
      assert.equal(req.headers.get("polymarket-proxy"), null)
      assert.equal(req.headers.get("polymarket-secret"), null)
      const body = await req.json()
      assert.deepEqual(body, JSON.parse(step.wire))
    }
    return Response.json(step.response)
  }
  const c = createPublicClient({ fetch })
  const s = await c.beginAuthentication({ wallet: address, credentials: creds }, signer).then(authenticateWith(signer))
  let result
  try {
    const p = row.params
    switch (row.operation) {
      case "openPerpsSession": {
        const input = { ...p }
        if (p.credentials) input.credentials = {
          ...p.credentials, privateKey: p.credentials.privateKey === "fixture" ? globalThis.fixtureKey() : "0x" + "02".repeat(32),
        }
        const session = await s.openPerpsSession(input)
        const keys = session.credentials, terms = session.builderAttribution
        assert.equal(keys.privateKey, globalThis.fixtureKey())
        assert.equal(keys.secret, secret)
        assert.equal(session.closed, false)
        await session.close()
        result = [keys.proxy, keys.expiresAt, "key-ok", "secret-ok", false,
          terms?.builderAddress ?? "-", terms?.feeRate ?? "-", session.closed].join(" ")
        break
      }
      case "revokePerpsCredentials":
        await s.revokePerpsCredentials(p)
        result = "revoked"
        break
      case "withdrawFromPerps":
        result = String(await s.withdrawFromPerps({ amount: BigInt(p.amount) }))
        break
      case "transferPerpsCollateral":
        result = String(await s.transferPerpsCollateral(p))
        break
      default: throw Error("unknown owner action")
    }
    assert.ok(!row.failure)
  } catch (e) {
    const category = { UserInputError: "input", RequestRejectedError: "rejected", UnexpectedResponseError: "schema" }[e.name]
    if (!category || row.failure !== category) throw e
    result = category
  } finally {
    await s.closeSubscriptions()
  }
  const opened = !row.failure && row.operation === "openPerpsSession"
  assert.equal(steps.length, 0)
  assert.equal(calls, opened ? (row.params.includeBuilderFills ? 3 : 2) : 0)
  assert.equal(closed, opened ? 1 : 0)
  assert.equal(Boolean(signed), row.steps.some(step => step.method !== "GET"))
  return [signed ?? "-", result].join(" ")
}

export async function replay(suite) {
  for (const row of JSON.parse(readFileSync("fixtures/" + suite + ".json"))) console.log(row.operation, await run(row))
}
