// Load the pinned PerpsSession with an in-memory signer in place of its private-key call.
// The real SDK builds, hashes, encodes and decodes each command. No upstream source is edited.
import assert from "node:assert/strict"
import { createRequire } from "node:module"
import { resolve } from "node:path"
import { pathToFileURL } from "node:url"

const root = resolve(process.argv[2])
const client = resolve(root, "packages/client")
const require = createRequire(resolve(client, "package.json"))
const { build } = createRequire(require.resolve("tsup"))("esbuild")
const outfile = resolve(client, ".compare/offline-perps.mjs")
const entry = resolve(client, "src/websockets/perps/session.ts")
const signing = resolve(client, "src/websockets/perps/signing.ts")
await build({
  stdin: {
    resolveDir: client,
    contents: [
      "export { PerpsSession } from './src/websockets/perps/session'",
      "export { approvePerpsBuilderFee } from './src/actions/perps/builders'",
      "export { ServiceClient } from './src/ServiceClient'",
    ].join("\n"),
  },
  platform: "node", format: "esm", packages: "external", bundle: true, outfile,
  plugins: [{
    name: "offline-perps-signer",
    setup(builder) {
      builder.onResolve({ filter: /^\.\/signing$/ }, args =>
        args.importer === entry ? { path: signing, namespace: "offline" } : undefined)
      builder.onLoad({ filter: /.*/, namespace: "offline" }, () => ({
        resolveDir: client,
        contents: [
          "import { createPerpsOpTypedDataPayload } from " + JSON.stringify(signing),
          "export function signPerpsOp(args) {",
          "  return globalThis.capturePerpsOp(createPerpsOpTypedDataPayload(args))",
          "}",
        ].join("\n"),
      }))
    },
  }],
})
export const { PerpsSession, approvePerpsBuilderFee, ServiceClient } = await import(pathToFileURL(outfile))
export const schemas = require("@polymarket/bindings/perps")
export const stamp = 1700000000000
export const proxy = "0x" + "0".repeat(39) + "3"
export const credentials = { proxy, secret: "stub only", privateKey: "unused", expiresAt: 4102444800000 }
export const signature = "0x" + "ab".repeat(64) + "1b"
export const signed = []
export const restUrl = "https://fixture.invalid"
export const wsUrl = "wss://fixture.invalid"
Date.now = () => stamp
globalThis.capturePerpsOp = typed => {
  assert.deepEqual(typed.domain, { name: "Polymarket", version: "1", chainId: 137 })
  assert.equal(typed.primaryType, "Op")
  assert.equal(Number(typed.message.ts), stamp)
  signed.push({ data: typed.message.data, salt: Number(typed.message.salt) })
  return signature
}
export function checkCommand(frame, expected) {
  const record = signed.shift()
  assert.ok(record)
  assert.equal(frame.ts, stamp)
  assert.equal(frame.salt, record.salt)
  assert.equal(frame.exp, expected.params.expiresAt)
  assert.equal(frame.sig, signature)
  assert.deepEqual(frame.op, JSON.parse(expected.wire))
  assert.equal(signed.length, 0)
  return record.data
}
export function session(fetch) {
  return new PerpsSession({ chainId: 137, credentials, restUrl, wsUrl, fetch, onClose: () => {} })
}
