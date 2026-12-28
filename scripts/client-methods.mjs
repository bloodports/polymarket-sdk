// Read the actual factory return types. A textual scan of top-level methods
// can miss nested intersections and methods inherited from other decorators.
import { createRequire } from "node:module"
import { resolve, basename } from "node:path"
const pkg = resolve(process.argv[2], "packages/client")
const ts = createRequire(resolve(pkg, "package.json"))("typescript")
const configPath = resolve(pkg, "tsconfig.build.json")
const config = ts.readConfigFile(configPath, ts.sys.readFile)
if (config.error) throw Error(config.error.messageText)
const inputs = ts.parseJsonConfigFileContent(config.config, ts.sys, pkg, undefined, configPath)
const program = ts.createProgram(inputs.fileNames.filter(f => !f.includes(".test")), inputs.options)
const checker = program.getTypeChecker()

// Optionally emit property paths of request arguments and returned models.
// Arrays use the same path as their elements. Expand union variants together.
// Keep page metadata separate and unwrap promises and paginator results.
const inspect = process.argv[3] === "--fields"
const contracts = {}
const leaf = ts.TypeFlags.StringLike | ts.TypeFlags.NumberLike | ts.TypeFlags.BooleanLike |
  ts.TypeFlags.BigIntLike | ts.TypeFlags.EnumLike | ts.TypeFlags.Void | ts.TypeFlags.Undefined |
  ts.TypeFlags.Null | ts.TypeFlags.Never | ts.TypeFlags.Any | ts.TypeFlags.Unknown
function fields(t, node, seen = new Set()) {
  if (!t || seen.has(t.id) || (t.flags & leaf)) return []
  if (t.isIntersection() && t.types.some(x => x.flags & leaf)) return []
  if (t.getCallSignatures().length || seen.size > 18) return []
  const symbol = t.getSymbol()?.name
  // A Zod validator is a callback supplied to the experimental command
  // executors. Keep the parameter, skip the validator library's own API.
  if (symbol === "ZodType") return []
  if (["Date", "Map", "ReadonlyMap", "Set", "ReadonlySet", "AbortSignal", "Error", "URL", "Uint8Array"].includes(symbol)) return []
  const parents = new Set(seen).add(t.id)
  if (t.isUnion()) return t.types.flatMap(x => fields(x, node, parents))
  if (checker.isArrayType(t) || checker.isTupleType(t))
    return checker.getTypeArguments(t).flatMap(x => fields(x, node, parents))
  if (t.aliasSymbol?.name === "Paginated" && t.aliasTypeArguments?.length)
    return fields(t.aliasTypeArguments[0], node, parents)
  if (symbol === "Promise") return fields(checker.getAwaitedType(t), node, parents)
  if (t.flags & ts.TypeFlags.TypeParameter) return fields(checker.getBaseConstraintOfType(t), node, parents)
  const out = []
  for (const p of t.getProperties()) {
    if (!/^[a-zA-Z0-9]/.test(p.name)) continue
    const d = p.valueDeclaration ?? p.declarations?.[0]
    if (d && (ts.isMethodDeclaration(d) || ts.isMethodSignature(d) ||
        (ts.getCombinedModifierFlags(d) & (ts.ModifierFlags.Private | ts.ModifierFlags.Protected)))) continue
    const v = checker.getTypeOfSymbolAtLocation(p, d ?? node)
    // An optional never field excludes a key from a union member. Only
    // count it when at least one member actually accepts a value.
    if (v.flags & (ts.TypeFlags.Never | ts.TypeFlags.Undefined)) continue
    out.push(p.name)
    for (const child of fields(v, d ?? node, parents)) out.push(p.name + "." + child)
  }
  return out
}
function collect(key, signatures, node) {
  const part = contracts[key] ??= {}
  const record = (key, t) => {
    const paths = fields(t, node)
    part[key] = [...new Set([...(part[key] ?? []), ...paths])].sort()
  }
  for (const sig of signatures) {
    for (const param of sig.parameters)
      record(param.name, checker.getTypeOfSymbolAtLocation(param, sig.declaration ?? node))
    record("result", sig.getReturnType())
  }
}

const actions = {}
for (const path of ["clients.ts", "websockets/perps/session.ts", "websockets/rfq/quoter.ts"]) {
  const file = program.getSourceFile(resolve(pkg, "src", path))
  for (const node of file.statements) {
    const name = node.name?.getText(file)
    let instance
    if (ts.isFunctionDeclaration(node) && ["createPublicClient", "createSecureClient"].includes(name)) {
      instance = checker.getAwaitedType(checker.getSignatureFromDeclaration(node).getReturnType())
    } else if (ts.isClassDeclaration(node) && ["PerpsSession", "RfqWebSocketSession"].includes(name)) {
      instance = checker.getTypeAtLocation(node)
    } else continue
    const methods = {}
    for (const p of instance.getProperties()) {
      if (!/^[a-z]/.test(p.name)) continue
      const d = p.valueDeclaration ?? p.declarations?.[0]
      if (d && (ts.getCombinedModifierFlags(d) & (ts.ModifierFlags.Private | ts.ModifierFlags.Protected))) continue
      const signatures = checker.getTypeOfSymbolAtLocation(p, d ?? node).getCallSignatures()
      if (!signatures.length) continue
      const source = signatures[0].declaration.getSourceFile().fileName
      const group = name === "PerpsSession" ? "perps-session" : name === "RfqWebSocketSession" ? "rfq-session" :
        source.includes("/decorators/") ? basename(source, ".ts") : "base"
      methods[p.name] = group
      if (inspect) collect(group + "/" + p.name, signatures, node)
    }
    actions[name] = methods
  }
}
console.log(JSON.stringify(inspect ? contracts : actions))
