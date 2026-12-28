// Observe public EOA workflows at the signer boundary. No transaction leaves memory.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const load = name => import(resolve(process.argv[2], ".compare/wallet_calls", name + ".js"))
const { createPublicClient } = await load("clients")
const { authenticateWith } = await load("workflow")
const address = "0x" + "0".repeat(39) + "1"
const creds = { key: "fixture", secret: "dGVzdC1zZWNyZXQ=", passphrase: "mock" }
const txHash = "0x" + "aa".repeat(32)
globalThis.fetch = () => { throw new Error("external fetch forbidden") }

async function run(row, standalone) {
  const traces = [], http = (row.http ?? []).slice(), rpc = (row.rpc ?? []).slice()
  const capture = (kind, req) => {
    assert.equal(req.chainId, 137)
    traces.push([kind, req.to.toLowerCase(), req.data.toLowerCase(), String(req.value ?? 0n)].join("/"))
  }
  const signer = {
    getAddress: async () => address,
    signTypedData: async () => { throw Error("unexpected signing attempt") },
    sendTransaction: async req => {
      capture("send", req)
      return {
        transactionId: null, transactionHash: txHash,
        wait: async () => { traces.push("wait"); return { transactionHash: txHash } },
      }
    },
  }
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    if (req.url === "https://clob.polymarket.com/auth/api-keys") return Response.json({ apiKeys: [creds.key] })
    if (req.url === "https://polygon.drpc.org/") {
      const body = await req.json()
      const answer = r => {
        const { result, ...expected } = rpc.shift()
        assert.equal(r.method, "eth_call")
        assert.equal(r.params[1], "latest")
        assert.deepEqual({ ...r.params[0], to: r.params[0].to.toLowerCase() }, expected)
        return { jsonrpc: "2.0", id: r.id, result }
      }
      return Response.json(Array.isArray(body) ? body.map(answer).reverse() : answer(body))
    }
    const step = http.shift()
    assert.equal(req.method, "GET")
    const actual = new URL(req.url), expected = new URL(step.url)
    actual.searchParams.sort()
    expected.searchParams.sort()
    assert.equal(actual.href, expected.href)
    return Response.json(JSON.parse(step.body))
  }
  const c = createPublicClient({ fetch })
  const s = await c.beginAuthentication({ wallet: address, credentials: creds }, signer).then(authenticateWith(signer))
  const p = { ...row.params }
  if (p.amount !== undefined && p.amount !== "max") p.amount = BigInt(p.amount)
  try {
    const op = row.operation
    if (standalone) {
      const flow = await standalone[op](s, p)
      if (op.startsWith("prepare")) {
        let handle
        for (;;) {
          const step = await flow.next(handle)
          if (step.done) break
          assert.match(step.value.kind, /^send.+Transaction$/)
          capture("prepare", step.value.request)
          handle = { transactionId: null, transactionHash: txHash, wait: async () => ({ transactionHash: txHash }) }
        }
        if (!traces.length) traces.push("empty")
      } else {
        assert.equal(flow.transactionHash, txHash)
        assert.equal(flow.transactionId, null)
      }
    } else if (op === "fetchTradingApprovalsState") {
      const v = p.user ? await s.fetchTradingApprovalsState(p) : await s.fetchTradingApprovalsState()
      traces.push(v.isFullyApproved ? "complete" : "missing")
      for (const a of v.missing.erc20) traces.push(["erc20", a.tokenAddress, a.spenderAddress, a.amount].join("/").toLowerCase())
      for (const a of v.missing.erc1155) traces.push(["erc1155", a.tokenAddress, a.operatorAddress].join("/").toLowerCase())
    } else if (op === "setupTradingApprovals") {
      await s.setupTradingApprovals()
      traces.push("done")
    } else if (op.startsWith("prepare")) {
      const flow = await s[op](p)
      const first = await flow.next()
      assert.equal(first.done, false)
      assert.equal(first.value.kind, "send" + op.slice(7) + "Transaction")
      capture("prepare", first.value.request)
      await flow.return()
    } else {
      const tx = await s[op](p)
      assert.equal(tx.transactionId, null)
      assert.equal(tx.transactionHash, txHash)
    }
    assert.ok(!row.failure || row.acceptedBy?.includes('ts'))
  } catch (e) {
    if (row.failure === "input" && e.name === "UserInputError") traces.push("input")
    else if (row.failure === "schema" && e.name === "UnexpectedResponseError") traces.push("schema")
    else throw e
  } finally {
    await s.closeSubscriptions()
  }
  assert.deepEqual([http.length, rpc.length], [0, 0])
  return traces.join(" ")
}

export async function replay(suite) {
  for (const row of JSON.parse(readFileSync("fixtures/" + suite + ".json"))) console.log(row.operation, await run(row))
}

export async function review(suite) {
  const actions = await import(resolve(process.argv[2], ".compare/standalone/actions/index.js"))
  const read = name => JSON.parse(readFileSync("fixtures/" + name + ".json"))
  const sources = Object.fromEntries(["wallet_calls", "wallet_positions", "wallet_approvals"].map(n => [n, read(n)]))
  for (const { operation, source, row } of read(suite)) {
    const input = sources[source][row - 1]
    assert.ok(input)
    console.log(operation, await run({ ...input, operation }, actions))
  }
}
