// Read the actual factory return types. A textual scan of top-level methods
// can miss nested intersections and methods inherited from other decorators.
import { createRequire } from "node:module"
import { resolve, basename, relative, sep } from "node:path"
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
const paginators = new Set()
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

// Link to the exact declaration behind each client, session and package
// entry point. Receiver annotations also apply to the methods it exposes.
const findOrigins = process.argv[3] === "--origins"
const origins = {}
function origin(id, surface, declaration, tags) {
  const file = declaration.getSourceFile()
  const path = relative(resolve(process.argv[2]), file.fileName).split(sep).join("/")
  if (!path.startsWith("packages/client/src/")) throw Error("Unexpected client source " + path)
  const line = file.getLineAndCharacterOfPosition(declaration.getStart(file)).line + 1
  const annotations = ["deprecated", "experimental"].filter(tag => tags.includes(tag))
  const sites = origins[id] ??= []
  sites.push({surface, path, line, annotations})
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
      if (findOrigins) {
        const tags = [...p.getJsDocTags(checker).map(t => t.name),
          ...ts.getJSDocTags(node).map(t => t.tagName.text)]
        origin(group + "/" + p.name, name, d ?? signatures[0].declaration, tags)
      }
      if (process.argv[3] === "--paginators" && signatures.some(sig => {
        const result = sig.getReturnType()
        return ["from", "firstPage"].every(key => result.getProperty(key))
      })) paginators.add(group + "/" + p.name)
      if (inspect) collect(group + "/" + p.name, signatures, node)
    }
    actions[name] = methods
  }
}
if (findOrigins) await packageExports()
console.log(JSON.stringify(findOrigins ? origins : process.argv[3] === "--exports" ? await packageExports() :
  process.argv[3] === "--types" ? packageTypes() :
  process.argv[3] === "--types-and-enums" ? packageTypes(true) :
  process.argv[3] === "--paginators" ? [...paginators].sort() : inspect ? contracts : actions))

// esbuild removes type-only star re-exports. The compiler checker alone
// reports hundreds of runtime symbols that cannot be imported by consumers.
// Use the original declaration for @internal and stability annotations.
async function packageExports() {
  const require = createRequire(resolve(pkg, "package.json"))
  const manifest = require("./package.json")
  const esbuild = createRequire(require.resolve("tsup"))("esbuild")
  const entries = Object.entries(manifest.exports).map(([name, entry]) => [
    name, resolve(pkg, entry.types.replace("./dist/", "./src/").replace(".d.ts", ".ts")),
  ])
  const { metafile } = await esbuild.build({
    entryPoints: entries.map(([, file]) => file),
    bundle: true, format: "esm", platform: "node", packages: "external",
    write: false, metafile: true, outdir: "build/in-memory", tsconfig: configPath,
  })
  const results = {}
  for (const [name, source] of entries) {
    const file = program.getSourceFile(source)
    const symbols = new Map(checker.getExportsOfModule(checker.getSymbolAtLocation(file)).map(s => [s.name, s]))
    const info = Object.values(metafile.outputs).find(out => out.entryPoint && resolve(out.entryPoint) === source)
    if (!info?.exports?.length) throw Error("No package exports for " + name)
    const groups = {}
    for (const key of [...info.exports].sort()) {
      const exported = symbols.get(key)
      if (!exported) throw Error("No declaration for " + key)
      const symbol = exported.flags & ts.SymbolFlags.Alias ? checker.getAliasedSymbol(exported) : exported
      const tags = symbol.getJsDocTags(checker).map(t => t.name)
      const type = checker.getTypeOfSymbolAtLocation(symbol, symbol.valueDeclaration)
      let group = type.getCallSignatures().length ? "functions" : type.getConstructSignatures().length ? "classes" : "values"
      if (key.endsWith("Error")) group = group === "classes" ? "errors" : "guards"
      if (tags.includes("internal")) group = "internal"
      const groupNames = groups[group] ??= []
      groupNames.push(key)
      if (findOrigins && group === "functions") origin(name + "/" + key, name, symbol.valueDeclaration, tags)
      for (const tag of ["experimental", "deprecated"]) if (tags.includes(tag)) (groups[tag] ??= []).push(key)
    }
    results[name] = groups
  }
  // This service is exposed by a property, outside both action inventories.
  const source = program.getSourceFile(resolve(pkg, "src", "ServiceClient.ts"))
  const decl = source.statements.find(node => ts.isClassDeclaration(node) && node.name?.text === "ServiceClient")
  const instance = checker.getTypeAtLocation(decl)
  const functions = instance.getProperties().filter(p => {
    if (!/^[a-z]/.test(p.name) || p.getJsDocTags(checker).some(tag => tag.name === "internal")) return false
    const node = p.valueDeclaration
    if (ts.getCombinedModifierFlags(node) & (ts.ModifierFlags.Private | ts.ModifierFlags.Protected)) return false
    return checker.getTypeOfSymbolAtLocation(p, node).getCallSignatures().length > 0
  }).map(p => p.name).sort()
  if (findOrigins) for (const key of functions) {
    const sym = instance.getProperty(key)
    origin("predictions/" + key, "predictions", sym.valueDeclaration, [
      ...sym.getJsDocTags(checker).map(t => t.name), ...ts.getJSDocTags(decl).map(t => t.tagName.text),
    ])
  }
  results.predictions = { functions, experimental: functions }
  return results
}

// Include the type facet of enums and classes. Both can also be values.
// Resolve aliases before determining whether a declaration is @internal.
function packageTypes(includeEnumValues = false) {
  const values = {}
  const manifest = createRequire(resolve(pkg, "package.json"))("./package.json")
  const results = {}
  for (const [name, entry] of Object.entries(manifest.exports)) {
    const source = resolve(pkg, entry.types.replace("./dist/", "./src/").replace(".d.ts", ".ts"))
    const file = program.getSourceFile(source)
    const groups = {}
    for (const exported of checker.getExportsOfModule(checker.getSymbolAtLocation(file))) {
      const symbol = exported.flags & ts.SymbolFlags.Alias ? checker.getAliasedSymbol(exported) : exported
      if (!(symbol.flags & ts.SymbolFlags.Type)) continue
      const tags = symbol.getJsDocTags(checker).map(t => t.name)
      if (tags.includes("internal")) continue
      const group = symbol.flags & ts.SymbolFlags.Enum ? "enum" : symbol.flags & ts.SymbolFlags.Class ? "class" :
        symbol.flags & ts.SymbolFlags.Interface ? "interface" : symbol.flags & ts.SymbolFlags.TypeAlias ? "type" : "other"
      if (includeEnumValues && group === "enum") {
        const constants = {}
        for (const decl of symbol.declarations ?? []) {
          if (!ts.isEnumDeclaration(decl)) continue
          for (const item of decl.members) {
            const wire = checker.getConstantValue(item)
            if (wire === undefined) throw Error("Non-constant enum member " + exported.name + "." + item.name.getText())
            constants[item.name.text] = wire
          }
        }
        if (!Object.keys(constants).length) throw Error("Missing declaration for " + exported.name)
        if (values[exported.name] && JSON.stringify(values[exported.name]) !== JSON.stringify(constants)) {
          throw Error("Different enum definitions for " + exported.name + " across public entry points")
        }
        values[exported.name] = constants
      }
      const members = groups[group] ??= []
      members.push(exported.name)
      for (const tag of ["experimental", "deprecated"]) if (tags.includes(tag)) (groups[tag] ??= []).push(exported.name)
    }
    for (const names of Object.values(groups)) names.sort()
    results[name] = groups
  }
  return includeEnumValues ? { types: results, values } : results
}
