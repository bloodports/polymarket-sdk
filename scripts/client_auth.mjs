// Authenticate through the unmodified public client. Only the signer and fetch are fake.
import assert from "node:assert/strict"
import { createHmac } from "node:crypto"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const load = name => import(resolve(process.argv[2], ".compare/client_auth", name + ".js"))
const { createPublicClient } = await load("clients")
const { authenticateWith } = await load("workflow")
const actions = await load("actions/auth")
const address = "0x" + "0".repeat(39) + "1"
const signature = "0x" + "ab".repeat(64) + "1b"
const creds = { key: "fixture", secret: "dGVzdC1zZWNyZXQ=", passphrase: "mock" }
Date.now = () => 1700000000000
globalThis.fetch = () => { throw new Error("external fetch forbidden") }
const hmac = (verb, path) => createHmac("sha256", "test-secret")
  .update("1700000000" + verb + path).digest("base64").replaceAll("+", "-").replaceAll("/", "_")

async function replay(row) {
  const requests = row.requests.slice()
  const op = row.operation
  const nonce = ["fresh","conflict"].includes(row.mode) ? 9 : 0
  let signatures = 0
  const signer = {
    getAddress: async () => address,
    signTypedData: async t => {
      assert.equal(++signatures, 1)
      assert.equal(t.domain.chainId, 137)
      assert.equal(t.domain.name, "ClobAuthDomain")
      assert.equal(t.primaryType, "ClobAuth")
      assert.equal(t.message.address, address)
      assert.equal(t.message.timestamp, "1700000000")
      assert.equal(Number(t.message.nonce), nonce)
      return signature
    },
  }
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    const { method, path, status, body, hmac: expected } = requests.shift()
    assert.equal(req.url, "https://clob.polymarket.com" + path)
    assert.equal(req.method, method)
    if (expected) assert.equal(hmac(method, path), expected)
    const header = k => req.headers.get("poly_" + k)
    if (header("nonce") !== null) {
      assert.equal(header("nonce"), String(nonce))
      assert.equal(header("signature"), signature)
    } else if (method === "DELETE" && path.endsWith("builder-api-key")) {
      assert.equal(header("builder_api_key"), "builder")
      assert.equal(header("builder_signature"), hmac(method, path))
    } else {
      assert.equal(header("api_key"), creds.key)
      assert.equal(header("passphrase"), creds.passphrase)
      assert.equal(header("signature"), hmac(method, path))
    }
    if (header("builder_api_key") === null) {
      assert.equal(header("timestamp"), "1700000000")
      assert.equal(header("address"), address)
    }
    return Response.json(body, { status })
  }
  const apiKey = op !== "revoke_builder_api_key" ? undefined : {
    isBuilderKey: true,
    authorize: ({ method, path }) => ({ POLY_BUILDER_API_KEY: "builder", POLY_BUILDER_SIGNATURE: hmac(method, path) }),
  }
  const c = createPublicClient({ fetch, apiKey })
  const params = row.mode === "fresh" ? { wallet: address, nonce } : { wallet: address, credentials: creds }
  if (row.mode === "conflict") params.nonce = nonce
  let s
  try {
    s = await c.beginAuthentication(params, signer).then(authenticateWith(signer))
    assert.equal(s.credentials.key, creds.key)
    if (op === "beginAuthentication") return signatures ? "activated" : "reused"
    if (op === "endAuthentication") {
      const pub = await s.endAuthentication()
      assert.throws(() => s.credentials)
      assert(pub.isPublicClient())
      return "public"
    }
    if (op === "closeSubscriptions") {
      await s.closeSubscriptions()
      return "closed"
    }
    if (op === "isPublicClient" || op === "isSecureClient") return [c[op](), s[op]()].join(" ")
    if (op === "credentials") return s.credentials.key
    if (op === "environment") return s.environment.name
    if (op === "signer") return s.signer.getAddress()
    if (op === "wallet") return s.account.wallet
    if (op === "wallet_type") return s.account.walletType === 0 ? "EOA" : String(s.account.walletType)
    const action = op.replace(/_([a-z])/g, (_, c) => c.toUpperCase())
    const v = await actions[action](s)
    if (action === "fetchApiKeys") return v.join(" ") || "empty"
    if (action === "createBuilderApiKey") return v.key
    if (action === "fetchBuilderApiKeys") {
      if (!v.length) return "empty"
      if (v.length === 1 && v[0].createdAt === "not-a-date") return "unparsed date"
      const dates = [v[1].createdAt, v[1].revokedAt].filter(Boolean).map(Date.parse)
      return [v[0].key, v[1].key, ...dates].join(" ")
    }
    return "ok"
  } catch (e) {
    if (op === "beginAuthentication" && e.name === "RequestRejectedError" && e.status === 403) return "denied"
    if (op === "endAuthentication") assert.throws(() => s.credentials)
    if (e.name === "RequestRejectedError") return "api " + e.status
    if (e.name === "UnexpectedResponseError") return "schema"
    if (e.name === "UserInputError") return "invalid"
    throw e
  } finally {
    await c.closeSubscriptions()
    if (s && op !== "endAuthentication") await s.closeSubscriptions()
    assert.equal(requests.length, 0)
  }
}
for (const row of JSON.parse(readFileSync("fixtures/client_auth.json"))) {
  const result = await replay(row)
  assert.equal(result, row.typescriptExpected ?? row.expected, row.operation)
  console.log(row.operation, result)
}
