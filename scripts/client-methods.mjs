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
    }
    actions[name] = methods
  }
}
console.log(JSON.stringify(actions))
