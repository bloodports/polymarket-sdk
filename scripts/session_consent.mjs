// The parent secure client signs owner consent separately from order commands.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { PerpsSession, credentials, restUrl, wsUrl, checkCommand, approvePerpsBuilderFee, ServiceClient } from "./perps_oracle.mjs"

async function run(row) {
  let calls = 0, hash
  const path = restUrl + "/v1/account/builder-approvals"
  const fetch = async (input, init) => {
    const req = new Request(input, init)
    const n = ++calls
    assert.equal(req.method, n === 2 ? "POST" : "GET")
    if (n === 1) {
      assert.equal(req.url, path + "?builder=" + row.builder)
      return Response.json(row.previous)
    }
    if (n === 2) {
      assert.equal(req.url, path)
      hash = checkCommand(await req.json(), row)
      return Response.json(row.response, { status: row.failure === "api 422" ? 422 : 200 })
    }
    assert.equal(n, 3)
    assert.equal(req.url, restUrl + "/v1/info/builder?address=" + row.builder)
    return Response.json(row.status)
  }
  const client = {
    environment: { chainId: 137 }, signer: { address: row.owner, signTypedData: globalThis.capturePerpsOp },
    perps: new ServiceClient({ fetch, root: restUrl }),
  }
  const s = new PerpsSession({
    credentials, restUrl, wsUrl, chainId: 137, fetch, onClose: () => {},
    builderAttribution: row.configured ? { builderAddress: row.configured, feeRate: "0.001" } : undefined,
    approveBuilderFee: approvePerpsBuilderFee.bind(null, client),
  })
  try {
    const value = row.operation === "approveBuilderFee"
      ? await s.approveBuilderFee(row.params) : await s.revokeBuilderFee(row.params.builderAddress)
    const b = s.builderAttribution
    return [hash, value.trader, value.builder, value.maxFeeRate, value.approvalVersion, value.timestamp,
      value.sequence, b?.builderAddress ?? "-", b?.feeRate ?? "-"]
  } catch (e) {
    if (e.name === "UserInputError") return ["-", "invalid"]
    if (e.name === "UnexpectedResponseError") return [hash, "schema"]
    if (e.name === "RequestRejectedError") return [hash, "api", e.status]
    throw e
  } finally {
    await s.close()
    assert.equal(calls, row.failure === "invalid" ? Number(Boolean(row.previous)) : !row.failure && row.status ? 3 : 2)
  }
}
for (const row of JSON.parse(readFileSync("fixtures/session_consent.json"))) {
  console.log(row.operation, ...await run(row))
}
