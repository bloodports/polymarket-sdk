// Invoke the low-level workflow exports on the very same fake requests
// used by the secure client's high-level actions.
import assert from "node:assert/strict"
import { resolve } from "node:path"
import { readFileSync } from "node:fs"
import { run } from "./gateway_oracle.mjs"

const load = name => import(resolve(process.argv[2], ".compare", name + ".js"))
const { createSecureClient, erc20TransferCall } = await load("standalone/index")
const actions = await load("standalone/actions/index")
const { completeWith } = await load("trading/workflow")
const cases = name => JSON.parse(readFileSync("fixtures/" + name + ".json"))
const sources = { wallet_relay: cases("wallet_relay"), wallet_plans: cases("wallet_plans") }

async function prepared(client, row, signer) {
  const p = row.params
  if (row.operation === "transferErc20") {
    const call = erc20TransferCall(p.tokenAddress, p.recipientAddress, BigInt(p.amount))
    const workflow = await actions.prepareGaslessTransaction(client, { calls: [call], metadata: p.metadata })
    const h = await completeWith(signer)(workflow)
    return [h.transactionId, (await h.wait()).transactionHash].join(" ")
  }
  assert.ok(row.operation === "executePlan" || row.operation === "executeCollateralReturnPlan")
  const plan = p.maxSpend === undefined
    ? await client.planCollateralReturn(p)
    : await client.planDirectionalSplit({ ...p, maxSpend: Number(p.maxSpend) })
  const workflow = await actions.prepareCollateralReturnExecution(client, { plan })
  const h = await completeWith(signer)(workflow)
  return [h.transactionId, h.transactionHash].join(" ")
}

for (const item of cases("relay_preparation")) {
  const row = sources[item.source][item.row - 1]
  assert.equal(item.operation, row.operation === "transferErc20" ? "prepareGaslessTransaction" : "prepareCollateralReturnExecution")
  const actual = await run(row, prepared, createSecureClient)
  assert.equal(actual, item.expected ?? row.expected)
  console.log(item.operation, item.row, actual)
}
