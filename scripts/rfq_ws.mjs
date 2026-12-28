import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"

const load = name => import(resolve(process.argv[2], ".compare/rfq_ws", name + ".js"))
const { createPublicClient } = await load("clients")
const { authenticateWith } = await load("workflow")
const address = "0x" + "0".repeat(39) + "1"
const creds = { key: "fixture", secret: "dGVzdC1zZWNyZXQ=", passphrase: "mock" }
Date.now = () => 1700000000000
globalThis.crypto.getRandomValues = bytes => { bytes.fill(0); bytes[bytes.length - 1] = 42; return bytes }
globalThis.fetch = () => { throw new Error("external fetch forbidden") }

async function run(row) {
  const steps = row.steps.slice()
  let signatures = 0
  const signer = {
    getAddress: async () => address,
    signTypedData: async t => {
      assert.equal(++signatures, 1)
      assert.equal(t.domain.chainId, 137)
      assert.equal(t.primaryType, "Order")
      assert.equal(String(t.message.timestamp), "1700000000")
      assert.equal(String(t.message.salt), "42")
      return "0x" + "ab".repeat(64) + "1b"
    },
  }
  let closes = 0, opens = 0
  globalThis.WebSocket = class Socket extends EventTarget {
    static OPEN = 1
    static CLOSED = 3
    constructor(url) {
      super()
      assert.equal(++opens, 1)
      assert.equal(url, "wss://combos-rfq-gateway-quoter.polymarket.com/ws/rfq")
      queueMicrotask(() => { this.readyState = 1; this.dispatchEvent(new Event("open")) })
    }
    send(text) {
      const step = steps.shift()
      assert.deepEqual(JSON.parse(text), JSON.parse(step.send))
      for (const msg of step.receive) this.dispatchEvent(new MessageEvent("message", { data: JSON.stringify(msg) }))
    }
    close() {
      closes++
      this.readyState = 3
      this.dispatchEvent(new Event("close"))
    }
  }
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    assert.equal(req.url, "https://clob.polymarket.com/auth/api-keys")
    return Response.json({ apiKeys: [creds.key] })
  }
  const c = createPublicClient({ fetch })
  const s = await c.beginAuthentication({ wallet: address, credentials: creds }, signer).then(authenticateWith(signer))
  let session
  try {
    session = row.operation === "connect" ? await s.webSockets.rfqQuoter.connect() : await s.openRfqSession()
    const next = async type => {
      const { value } = await session[Symbol.asyncIterator]().next()
      assert.equal(value.type, type)
      return value
    }
    const p = row.params
    const market = e => [e.type, e.rfqId, e.conditionId, e.legPositionIds.join(","), e.direction, e.side].join(" ")
    switch (row.operation) {
      case "openRfqSession": {
        if (!p.execution) return "ready"
        const e = await next("execution_update")
        return [e.type, e.rfqId, e.status, e.txHash ?? "-"].join(" ")
      }
      case "connect":
        assert.equal(await s.webSockets.rfqQuoter.connect(), session)
        return "ready"
      case "close":
        await session.close()
        await session.close()
        assert.ok(session.closed)
        if (p.afterClose) {
          await assert.rejects(session.cancelQuote({ rfqId: "r", quoteId: "q" }), { name: "TransportError" })
          return "blocked"
        }
        return "closed"
      case "quote": {
        const q = await next("quote_request")
        const ack = await q.quote(p)
        const t = await next("trade")
        return [ack.rfqId, ack.quoteId, market(q), q.requestorPublicId, q.yesPositionId, q.noPositionId,
          q.requestedSize.unit, q.requestedSize.value, q.submissionDeadline, market(t), t.requesterId,
          t.price, t.size, t.executedAt].join(" ")
      }
      case "cancelQuote": {
        const a = await session.cancelQuote({ rfqId: "r", quoteId: "q" })
        return [a.rfqId, a.quoteId].join(" ")
      }
      case "respondToConfirmation": {
        const e = await next("confirmation_request")
        const a = await (p.decision === "CONFIRM" ? e.confirm() : e.decline())
        return [a.rfqId, a.quoteId, market(e), e.quoteId, e.signerAddress.toLowerCase(), e.makerAddress.toLowerCase(),
          e.signatureType, e.yesPositionId, e.noPositionId, e.fillSize, e.price, e.confirmBy].join(" ")
      }
      default: throw Error("unknown RFQ action")
    }
  } catch (e) {
    if (row.failure === "auth" && e.name === "TransportError") return "auth"
    if (row.failure === "invalid" && e.name === "UserInputError") return "invalid"
    if (row.failure && e.name.endsWith("RejectedError") && e.code === row.failure) return e.code
    throw e
  } finally {
    await session?.close()
    await s.closeSubscriptions()
    assert.equal(closes, 1)
    assert.equal(steps.length, 0)
    assert.equal(signatures, row.operation === "quote" && row.failure !== "invalid" ? 1 : 0)
  }
}
for (const row of JSON.parse(readFileSync("fixtures/rfq_ws.json"))) {
  console.log(row.operation, await run(row))
}
