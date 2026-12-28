// The pinned clients authenticate and run their workflows against an in-memory relayer.
import assert from "node:assert/strict"
import { createRequire } from "node:module"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const load = name => import(resolve(process.argv[2], ".compare/session_keys", name + ".js"))
const { createSecureClient } = await load("clients")
const { relayerApiKey } = await load("authorization")
const TypedData = createRequire(resolve(process.argv[2], "packages/client/package.json"))("ox/TypedData")
const address = "0x" + "0".repeat(39) + "1"
const creds = { key: "fixture", secret: "dGVzdC1zZWNyZXQ=", passphrase: "mock" }
const apiKey = relayerApiKey({ address, key: "relay-key" })
const signature = "0x" + "ab".repeat(64) + "1b"
const relayer = "https://relayer-v2.polymarket.com"
const clob = "https://clob.polymarket.com"
globalThis.fetch = () => { throw new Error("external fetch forbidden") }
Date.now = () => 1700000000000

function projectKey(k) {
  return [k.address.toLowerCase(), k.validUntil, k.scopes.join(",")].join("/")
}

async function plan(s, row) {
  const request = { ...row.params }
  if (request.maxSpend !== undefined) request.maxSpend = Number(request.maxSpend)
  const p = request.maxSpend === undefined ? await s.planCollateralReturn(request) : await s.planDirectionalSplit(request)
  if (row.operation.startsWith("execute")) {
    const handle = await s[row.operation]({ plan: p })
    return [handle.transactionId, handle.transactionHash].join(" ")
  }
  const positions = rows => rows.map(v => v.positionId + "/" + v.amount).join(",") || "-"
  const targets = (p.routerCalls ?? [p.routerCall]).map(c => c.to.toLowerCase() + "/" + c.data)
  const ops = p.operations.map(o => {
    const m = o.sourceMerge
    return [o.kind, o.amount, o.conditionId, o.eventId, o.positionId, o.conditionIndex, o.lowLine,
      o.highLine, o.outcome, o.pusdIn, o.pusdOut, m?.transactionHash, m?.logIndex, m?.originalAmount,
      m?.outstandingAmount].map(v => v ?? "-").join("/")
  })
  return [p.planHash, p.blockNumber, p.scope ?? "combo", p.chainId, p.wallet.toLowerCase(),
    p.startingPusd, p.netPusdOut, p.finalPusd, p.requiredPusdInput, p.estimatedCost, p.operationCount, p.truncated,
    positions(p.requiredPositions), positions(p.positionSummary.consumed), positions(p.positionSummary.created),
    p.candidatePositionIds.join(",") || "-", targets.join(",") || "-", ...ops].join(" ")
}

async function act(s, row) {
  const p = row.params
  switch (row.operation) {
    // Both SDKs prepare the selected wallet in createSecureClient.
    // Python also exposes the two deprecated readiness methods.
    case "setup_gasless_wallet": case "is_gasless_ready": return s.account.wallet.toLowerCase()
    case "transferErc20": {
      const h = await s.transferErc20({ ...p, amount: BigInt(p.amount) })
      const done = await h.wait()
      return [h.transactionId, done.transactionHash].join(" ")
    }
    case "planCollateralReturn": case "planDirectionalSplit":
    case "executePlan": case "executeCollateralReturnPlan": return plan(s, row)
    case "fetchSessionKeys": return (await s.fetchSessionKeys()).map(projectKey).join(" ") || "none"
    case "authorizeSessionKey": {
      const result = await s.authorizeSessionKey(p)
      return [projectKey(result.sessionKey), result.transaction.transactionId, result.transaction.transactionHash].join(" ")
    }
    case "revokeSessionKey": await s.revokeSessionKey(p); return "revoked"
    default: throw Error("unknown workflow")
  }
}

export async function run(row, action = act, clientFactory = createSecureClient) {
  const steps = row.steps.slice(), signatures = []
  const signer = {
    getAddress: async () => address,
    signMessage: async message => {
      signatures.push(message)
      return signature
    },
    signTypedData: async t => {
      const signed = TypedData.getSignPayload(t)
      assert.equal(TypedData.getSignPayload(JSON.parse(row.batches?.[signatures.length] ?? row.typed)), signed)
      signatures.push(signed)
      return signature
    },
  }
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    const url = new URL(req.url)
    if (url.origin === "https://polygon.drpc.org") {
      const step = steps.shift(), call = await req.json()
      assert.equal(req.url, step.url)
      assert.equal(req.headers.get("poly_api_key"), null)
      assert.equal(req.headers.get("relayer_api_key"), null)
      assert.deepEqual({ ...call, id: 1 }, JSON.parse(step.wire))
      return Response.json({ ...step.response, id: call.id })
    }
    if (url.origin === clob) {
      assert.equal(req.headers.get("poly_api_key"), creds.key)
      assert.ok(req.headers.get("poly_signature"))
      assert.equal(req.headers.get("relayer_api_key"), null)
      if (!row.deployment && url.pathname === "/auth/api-keys") return Response.json({ apiKeys: [creds.key] })
    } else {
      assert.equal(req.headers.get("relayer_api_key"), "relay-key")
      assert.equal(req.headers.get("relayer_api_key_address"), address)
      assert.equal(req.headers.get("poly_api_key"), null)
    }
    if (url.origin === relayer && url.pathname === "/deployed" && !row.deployment) {
      assert.equal(url.searchParams.get("address").toLowerCase(), row.wallet)
      return Response.json({ deployed: true })
    }
    const step = steps.shift()
    assert.equal(req.url.toLowerCase(), (step.typescriptUrl ?? step.url).toLowerCase())
    assert.equal(req.method, step.wire ? "POST" : "GET")
    assert.equal(req.headers.get("idempotency-key"), step.idempotency ?? null)
    if (step.wire) assert.deepEqual(await req.json(), JSON.parse(step.wire))
    return Response.json(step.response, { status: step.status ?? 200 })
  }
  let result, s
  try {
    s = await clientFactory({ fetch, signer, wallet: row.defaultWallet ? undefined : row.wallet, credentials: creds, apiKey })
    result = await action(s, row, signer)
    assert.ok(!row.failure)
  } catch (e) {
    const category = { RequestRejectedError: "rejected", UserInputError: "input", UnexpectedResponseError: "schema", TransactionFailedError: "failed" }[e.name]
    if (!category || category !== row.failure) throw e
    result = category
  } finally {
    await s?.closeSubscriptions()
  }
  assert.equal(steps.length, 0)
  assert.ok(signatures.length <= (row.batches?.length ?? 1))
  return [signatures.join(",") || "-", result].join(" ")
}

export async function replay(suite) {
  for (const row of JSON.parse(readFileSync("fixtures/" + suite + ".json"))) console.log(row.operation, await run(row))
}
