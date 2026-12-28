// Public package exports only. Encode synthetic inputs and never send a transaction.
import assert from "node:assert/strict"
import { resolve } from "node:path"
import { readFileSync } from "node:fs"

const load = name => import(resolve(process.argv[2], ".compare/standalone", name + ".js"))
const api = await load("index")
const { builderApiKey } = await load("node")
const target = "0x" + "01".repeat(20)
const token = "0x" + "ab".repeat(20)
const owner = "0x" + "cd".repeat(20)
const market = "0x" + "dd".repeat(32)
const event = "0x02111111111111111111111111111111110003000000000000000000ff"
const legs = [1, 2, 3].map(i => BigInt("0x01" + "00".repeat(29) + "0" + i + "00"))
const condition = "0x01" + "00".repeat(29) + "01"
const keys = { key: "fake", passphrase: "test", secret: "YnVpbGRlcg==" }
globalThis.fetch = () => { throw Error("offline") }
Date.now = () => 1700000000000

function encode(row) {
  const name = row.operation
  const n = BigInt(row.amount ?? 0)
  switch (name) {
    case "erc20ApprovalCall":
    case "erc20TransferCall": return api[name](target, token, n)
    case "erc1155ApprovalForAllCall": return api[name](target, token, row.approved)
    case "ctfSplitPositionCall":
    case "ctfMergePositionsCall": return api[name](target, token, market, n)
    case "ctfRedeemPositionsCall": return api[name](target, token, market)
    case "combinatorialPrepareConditionCall": return api[name](target, legs.slice(0, row.third ? 3 : 2))
    case "routerSplitCall":
    case "routerMergeCall": return api[name](target, condition + (row.padded ? "00" : ""), n)
    case "routerRedeemCall": return api[name](target, condition + (row.padded ? "00" : ""), row.outcome, n)
    case "routerConvertCall": return api[name](target, event + (row.padded ? "000000" : ""), row.index, n)
    case "routerHorizontalSplitCall":
    case "routerHorizontalMergeCall": return api[name](target, event + (row.padded ? "000000" : ""), n)
    case "perpsDepositCall": return api[name](target, token, n, owner)
    default: throw Error("unexpected operation " + name)
  }
}

async function run(row) {
  const { operation, method, path, body } = row
  if (operation === "buildHmacSignature") {
    return api.buildHmacSignature(keys.secret, 1700000000, method, path, body || undefined)
  }
  if (operation === "builderApiKey") {
    const key = builderApiKey(keys)
    assert.ok(key.isBuilderKey && key.supportGasless)
    const proof = await key.authorize({ method, path, body: body || undefined })
    assert.equal(proof.POLY_BUILDER_TIMESTAMP, "1700000000")
    assert.equal(proof.POLY_BUILDER_API_KEY, keys.key)
    assert.equal(proof.POLY_BUILDER_PASSPHRASE, keys.passphrase)
    return proof.POLY_BUILDER_SIGNATURE
  }
  try {
    const call = encode(row)
    return call.to + " " + call.data
  } catch (e) {
    if (e.name !== "UserInputError") throw e
    return "invalid"
  }
}
for (const row of JSON.parse(readFileSync("fixtures/root_helpers.json"))) {
  console.log(row.operation, await run(row))
}
