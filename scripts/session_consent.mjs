// The parent secure client signs owner consent separately from order commands.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { PerpsSession, credentials, restUrl, wsUrl, checkCommand, approvePerpsBuilderFee, ServiceClient } from "./perps_oracle.mjs"

async function run(row, malformed) {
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
      return Response.json(malformed ? {} : row.response)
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
    builderAttribution: { builderAddress: row.builder, feeRate: "0.001" },
    approveBuilderFee: approvePerpsBuilderFee.bind(null, client),
  })
  try {
    const v = await s[row.operation](row.status ? row.params : undefined)
    const fields = [v.approvalVersion, v.maxFeeRate, s.builderAttribution?.feeRate ?? "none"]
    assert.equal(fields.join(" "), row.expected)
    return [hash, ...fields]
  } finally {
    await s.close()
    assert.equal(calls, !malformed && row.status ? 3 : 2)
  }
}
for (const row of JSON.parse(readFileSync("fixtures/session_consent.json"))) {
  const values = await run(row, false)
  await assert.rejects(() => run(row, true), e => e.name === "UnexpectedResponseError")
  console.log(row.operation, ...values)
}
