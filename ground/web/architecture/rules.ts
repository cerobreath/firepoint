import { createHash } from "node:crypto"
import { posix } from "node:path"

import * as ts from "typescript"

export type Project = Map<string, string>

export type Violation = { rule: string; file: string; detail: string }

export const SHADCN_GENERATED_DIRS = ["src/components/ui/"]
export const SHADCN_GENERATED_FILES = [
  "src/components/theme-provider.tsx",
  "src/hooks/use-mobile.ts",
  "src/lib/utils.ts",
]
export const SHARED_DIRS = [
  "components",
  "hooks",
  "lib",
  "types",
  "utils",
  "config",
  "stores",
]
export const FEATURE_SUBDIRS = [
  "api",
  "components",
  "hooks",
  "stores",
  "types",
  "utils",
]
export const BANNED_INTRINSICS = [
  "button",
  "input",
  "select",
  "option",
  "textarea",
  "dialog",
  "label",
  "progress",
  "meter",
  "details",
  "summary",
  "table",
  "form",
  "a",
]
export const BANNED_UI_KITS = [
  /^@mui\//,
  /^antd(\/|$)/,
  /^@chakra-ui\//,
  /^@headlessui\//,
  /^@ui-sdk\//,
  /^@mantine\//,
  /^react-bootstrap(\/|$)/,
  /^@ark-ui\//,
  /^@base-ui-components\//,
  /^@nextui-org\//,
  /^@heroui\//,
  /^daisyui(\/|$)/,
]
export const RADIX = /^(radix-ui|@radix-ui\/.+)$/
export const NETWORK_LIBS = /^(axios|ky|ofetch|got|superagent)(\/|$)/
const API_VERBS = [
  "get",
  "create",
  "update",
  "delete",
  "review",
  "import",
  "sign",
]

export const isShadcnGenerated = (f: string) =>
  SHADCN_GENERATED_FILES.includes(f) ||
  SHADCN_GENERATED_DIRS.some((d) => f.startsWith(d))

export const isTestFile = (f: string) =>
  /\/__tests__\//.test(f) || /\.test\.tsx?$/.test(f)

export type Layer =
  | { kind: "shadcn" }
  | { kind: "shared"; dir: string }
  | { kind: "feature"; name: string }
  | { kind: "app" }
  | { kind: "testing" }
  | { kind: "entry" }
  | { kind: "outside" }

export function layerOf(f: string): Layer {
  if (!f.startsWith("src/")) return { kind: "outside" }
  if (isShadcnGenerated(f)) return { kind: "shadcn" }
  const [, top, second] = f.split("/")
  if (top === "app") return { kind: "app" }
  if (top === "features") return { kind: "feature", name: second ?? "" }
  if (top === "testing") return { kind: "testing" }
  if (SHARED_DIRS.includes(top)) return { kind: "shared", dir: top }
  return { kind: "entry" }
}

const layerName = (l: Layer) =>
  l.kind === "feature"
    ? `feature:${l.name}`
    : l.kind === "shared"
      ? `shared:${l.dir}`
      : l.kind

export type ImportRef = { spec: string; line: number; typeOnly: boolean }

const parseCache = new Map<string, ts.SourceFile>()
export function sourceFile(path: string, text: string): ts.SourceFile {
  const key = createHash("sha1")
    .update(path)
    .update("\0")
    .update(text)
    .digest("hex")
  let sf = parseCache.get(key)
  if (!sf) {
    sf = ts.createSourceFile(
      path,
      text,
      ts.ScriptTarget.Latest,
      true,
      path.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS
    )
    parseCache.set(key, sf)
  }
  return sf
}

const lineOf = (sf: ts.SourceFile, node: ts.Node) =>
  sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1

export function importsOf(path: string, text: string): ImportRef[] {
  const sf = sourceFile(path, text)
  const out: ImportRef[] = []
  const visit = (node: ts.Node) => {
    if (
      (ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) &&
      node.moduleSpecifier &&
      ts.isStringLiteral(node.moduleSpecifier)
    ) {
      const typeOnly = ts.isImportDeclaration(node)
        ? !!node.importClause?.isTypeOnly
        : node.isTypeOnly
      out.push({
        spec: node.moduleSpecifier.text,
        line: lineOf(sf, node),
        typeOnly,
      })
    } else if (
      ts.isCallExpression(node) &&
      node.expression.kind === ts.SyntaxKind.ImportKeyword &&
      node.arguments[0] &&
      ts.isStringLiteral(node.arguments[0])
    ) {
      out.push({
        spec: node.arguments[0].text,
        line: lineOf(sf, node),
        typeOnly: false,
      })
    } else if (
      ts.isImportTypeNode(node) &&
      ts.isLiteralTypeNode(node.argument) &&
      ts.isStringLiteral(node.argument.literal)
    ) {
      out.push({
        spec: node.argument.literal.text,
        line: lineOf(sf, node),
        typeOnly: true,
      })
    }
    ts.forEachChild(node, visit)
  }
  visit(sf)
  return out
}

const EXTS = ["", ".ts", ".tsx", "/index.ts", "/index.tsx"]

export function resolveImport(
  spec: string,
  from: string,
  files: Set<string>
): string | null {
  let base: string
  if (spec.startsWith("@/")) base = `src/${spec.slice(2)}`
  else if (spec.startsWith("."))
    base = posix.normalize(posix.join(posix.dirname(from), spec))
  else return null
  for (const ext of EXTS) if (files.has(base + ext)) return base + ext
  return base.match(/\.(css|svg|png|jpe?g|webp|json)$/)
    ? null
    : `${base} (unresolved)`
}

const codeFiles = (p: Project) =>
  [...p.keys()].filter(
    (f) => f.startsWith("src/") && /\.(ts|tsx)$/.test(f) && !f.endsWith(".d.ts")
  )

export function checkLayers(p: Project): Violation[] {
  const files = new Set(p.keys())
  const out: Violation[] = []
  for (const f of codeFiles(p)) {
    const from = layerOf(f)
    const test = isTestFile(f)
    for (const imp of importsOf(f, p.get(f)!)) {
      const target = resolveImport(imp.spec, f, files)
      if (target === null) continue
      if (target.endsWith("(unresolved)")) {
        out.push({
          rule: "unresolved-import",
          file: f,
          detail: `line ${imp.line}: ${imp.spec}`,
        })
        continue
      }
      if (!/\.(ts|tsx)$/.test(target)) continue
      const to = layerOf(target)
      if (!allowed(from, to, test)) {
        out.push({
          rule: "layer",
          file: f,
          detail: `line ${imp.line}: ${layerName(from)} must not import ${layerName(to)} (${imp.spec})`,
        })
      }
    }
  }
  return out
}

function allowed(from: Layer, to: Layer, test: boolean): boolean {
  if (to.kind === "testing") return test || from.kind === "testing"
  switch (from.kind) {
    case "shadcn":
      return to.kind === "shadcn"
    case "shared":
      return to.kind === "shared" || to.kind === "shadcn"
    case "feature":
      return (
        to.kind === "shared" ||
        to.kind === "shadcn" ||
        (to.kind === "feature" && to.name === from.name)
      )
    case "app":
    case "testing":
      return to.kind !== "entry"
    case "entry":
      return to.kind === "app" || to.kind === "shared" || to.kind === "shadcn"
    default:
      return false
  }
}

export function checkCycles(p: Project): Violation[] {
  const files = new Set(p.keys())
  const graph = new Map<string, string[]>()
  for (const f of codeFiles(p)) {
    graph.set(
      f,
      importsOf(f, p.get(f)!)
        .filter((i) => !i.typeOnly)
        .map((i) => resolveImport(i.spec, f, files))
        .filter((t): t is string => !!t && !t.endsWith("(unresolved)"))
    )
  }
  let index = 0
  const idx = new Map<string, number>()
  const low = new Map<string, number>()
  const stack: string[] = []
  const on = new Set<string>()
  const out: Violation[] = []
  const strong = (v: string) => {
    idx.set(v, index)
    low.set(v, index++)
    stack.push(v)
    on.add(v)
    for (const w of graph.get(v) ?? []) {
      if (!idx.has(w)) {
        strong(w)
        low.set(v, Math.min(low.get(v)!, low.get(w)!))
      } else if (on.has(w)) low.set(v, Math.min(low.get(v)!, idx.get(w)!))
    }
    if (low.get(v) === idx.get(v)) {
      const comp: string[] = []
      let w: string
      do {
        w = stack.pop()!
        on.delete(w)
        comp.push(w)
      } while (w !== v)
      const self = (graph.get(v) ?? []).includes(v)
      if (comp.length > 1 || self)
        out.push({
          rule: "cycle",
          file: comp.sort()[0],
          detail: comp.sort().join(" -> "),
        })
    }
  }
  for (const v of graph.keys()) if (!idx.has(v)) strong(v)
  return out
}

export function checkFeatureLayout(p: Project): Violation[] {
  const out: Violation[] = []
  for (const f of p.keys()) {
    if (!f.startsWith("src/features/")) continue
    const parts = f.split("/")
    if (parts.length < 5) {
      out.push({
        rule: "feature-layout",
        file: f,
        detail:
          "files must live in a feature subfolder (api, components, hooks, stores, types, utils)",
      })
      continue
    }
    const sub = parts[3]
    if (!FEATURE_SUBDIRS.includes(sub))
      out.push({
        rule: "feature-layout",
        file: f,
        detail: `unknown feature subfolder '${sub}'`,
      })
    if (/(^|\/)index\.tsx?$/.test(f))
      out.push({
        rule: "no-barrel",
        file: f,
        detail:
          "features import files directly; barrel index files are forbidden",
      })
  }
  return out
}

const KEBAB = /^[a-z0-9]+(-[a-z0-9]+)*$/

export function checkNaming(p: Project): Violation[] {
  const out: Violation[] = []
  for (const f of p.keys()) {
    if (!f.startsWith("src/")) continue
    const parts = f.split("/").slice(1)
    const file = parts.pop()!
    for (const dir of parts)
      if (dir !== "__tests__" && !KEBAB.test(dir))
        out.push({
          rule: "naming",
          file: f,
          detail: `folder '${dir}' is not kebab-case`,
        })
    if (/\.(ts|tsx)$/.test(file) && !KEBAB.test(file.split(".")[0]))
      out.push({
        rule: "naming",
        file: f,
        detail: `file '${file}' is not kebab-case`,
      })
  }
  return out
}

export function checkPureShadcn(p: Project): Violation[] {
  const out: Violation[] = []
  for (const f of codeFiles(p)) {
    if (isShadcnGenerated(f)) continue
    const text = p.get(f)!
    for (const imp of importsOf(f, text)) {
      if (BANNED_UI_KITS.some((r) => r.test(imp.spec)))
        out.push({
          rule: "ui-kit",
          file: f,
          detail: `line ${imp.line}: '${imp.spec}' is not shadcn`,
        })
      if (RADIX.test(imp.spec))
        out.push({
          rule: "radix-direct",
          file: f,
          detail: `line ${imp.line}: use the shadcn component from @/components/ui instead of '${imp.spec}'`,
        })
    }
    if (!f.endsWith(".tsx") || isTestFile(f)) continue
    const sf = sourceFile(f, text)
    const visit = (node: ts.Node) => {
      if (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) {
        const tag = node.tagName.getText(sf)
        if (BANNED_INTRINSICS.includes(tag)) {
          out.push({
            rule: "hand-rolled",
            file: f,
            detail: `line ${lineOf(sf, node)}: <${tag}> - use the shadcn component`,
          })
        }
        if (/^[a-z]/.test(tag)) {
          for (const attr of node.attributes.properties) {
            if (ts.isJsxAttribute(attr) && attr.name.getText(sf) === "role") {
              out.push({
                rule: "hand-rolled",
                file: f,
                detail: `line ${lineOf(sf, node)}: role= on <${tag}> - an ARIA widget must be a shadcn component`,
              })
            }
          }
        }
      }
      ts.forEachChild(node, visit)
    }
    visit(sf)
  }
  for (const f of p.keys()) {
    if (f.startsWith("src/components/") && !isShadcnGenerated(f)) {
      out.push({
        rule: "custom-shared-component",
        file: f,
        detail:
          "src/components holds only shadcn CLI output; compose screens in features or app",
      })
    }
  }
  return out
}

export function checkDataAccess(p: Project): Violation[] {
  const out: Violation[] = []
  for (const f of codeFiles(p)) {
    const l = layerOf(f)
    if (
      l.kind === "shadcn" ||
      isTestFile(f) ||
      l.kind === "testing" ||
      (l.kind === "shared" && l.dir === "lib")
    )
      continue
    const text = p.get(f)!
    for (const imp of importsOf(f, text)) {
      if (NETWORK_LIBS.test(imp.spec))
        out.push({
          rule: "data-access",
          file: f,
          detail: `line ${imp.line}: HTTP clients live only in src/lib/api-client.ts`,
        })
    }
    const sf = sourceFile(f, text)
    const visit = (node: ts.Node) => {
      if (
        ts.isCallExpression(node) &&
        ts.isIdentifier(node.expression) &&
        node.expression.text === "fetch"
      ) {
        out.push({
          rule: "data-access",
          file: f,
          detail: `line ${lineOf(sf, node)}: fetch() outside src/lib`,
        })
      }
      if (
        ts.isNewExpression(node) &&
        ts.isIdentifier(node.expression) &&
        ["EventSource", "XMLHttpRequest", "WebSocket"].includes(
          node.expression.text
        )
      ) {
        out.push({
          rule: "data-access",
          file: f,
          detail: `line ${lineOf(sf, node)}: new ${node.expression.text} outside src/lib`,
        })
      }
      ts.forEachChild(node, visit)
    }
    visit(sf)
    if (l.kind === "feature" && f.split("/")[3] !== "api") {
      for (const imp of importsOf(f, text)) {
        if (imp.spec === "@/lib/api-client" && !imp.typeOnly) {
          out.push({
            rule: "data-access",
            file: f,
            detail: `line ${imp.line}: only features/*/api may call the api client`,
          })
        }
      }
    }
  }
  return out
}

const pascal = (kebab: string) =>
  kebab.replace(/(^|-)([a-z0-9])/g, (_, __, c: string) => c.toUpperCase())

const isApiFile = (f: string) => {
  const parts = f.split("/")
  const inFeature = parts[1] === "features" && parts[3] === "api"
  const inSharedApi =
    parts[1] === "lib" && parts[2] === "api" && parts.length === 5
  return inFeature || inSharedApi
}

export function checkApiLayer(p: Project): Violation[] {
  const out: Violation[] = []
  for (const f of codeFiles(p)) {
    if (!isApiFile(f) || isTestFile(f)) continue
    const parts = f.split("/")
    const base = parts[parts.length - 1].replace(/\.tsx?$/, "")
    if (base === "keys") {
      if (!/export const \w+Keys = \{/.test(p.get(f)!))
        out.push({
          rule: "api-layer",
          file: f,
          detail: "keys.ts must export a <domain>Keys factory object",
        })
      continue
    }
    const [verb, ...rest] = base.split("-")
    if (!API_VERBS.includes(verb) || rest.length === 0) {
      out.push({
        rule: "api-layer",
        file: f,
        detail: `api file must be named <${API_VERBS.join("|")}>-<entity>.ts`,
      })
      continue
    }
    const text = p.get(f)!
    const sf = sourceFile(f, text)
    const exported = new Set<string>()
    sf.forEachChild((n) => {
      if (
        ts.isVariableStatement(n) &&
        n.modifiers?.some((m) => m.kind === ts.SyntaxKind.ExportKeyword)
      ) {
        n.declarationList.declarations.forEach(
          (d) => ts.isIdentifier(d.name) && exported.add(d.name.text)
        )
      }
      if (
        ts.isFunctionDeclaration(n) &&
        n.name &&
        n.modifiers?.some((m) => m.kind === ts.SyntaxKind.ExportKeyword)
      )
        exported.add(n.name.text)
    })
    if (!importsOf(f, text).some((i) => i.spec === "@/lib/api-client"))
      out.push({
        rule: "api-layer",
        file: f,
        detail: "must call the server through @/lib/api-client",
      })
    const entity = pascal(rest.join("-"))
    if (verb === "get") {
      for (const name of [
        `get${entity}`,
        `get${entity}QueryOptions`,
        `use${entity}`,
      ]) {
        if (!exported.has(name))
          out.push({
            rule: "api-layer",
            file: f,
            detail: `query file must export ${name}`,
          })
      }
      if (!/\b(queryOptions|infiniteQueryOptions)(<[^]*?>)?\(/.test(text))
        out.push({
          rule: "api-layer",
          file: f,
          detail: "query options must be built with queryOptions()",
        })
    } else {
      const fn = `${verb}${entity}`
      for (const name of [fn, `use${pascal(verb)}${entity}`]) {
        if (!exported.has(name))
          out.push({
            rule: "api-layer",
            file: f,
            detail: `mutation file must export ${name}`,
          })
      }
      if (!/\buseMutation\(/.test(text))
        out.push({
          rule: "api-layer",
          file: f,
          detail: "mutation hook must use useMutation()",
        })
      if (!/InputSchema\b/.test(text))
        out.push({
          rule: "api-layer",
          file: f,
          detail: `mutation input must be a zod <${verb}${entity}>InputSchema`,
        })
    }
  }
  return out
}

export type ShadcnLock = {
  style: string
  registryItems: string[]
  files: Record<string, string>
}

export function checkShadcnLock(
  p: Project,
  lock: ShadcnLock,
  componentsJson: { style: string }
): Violation[] {
  const out: Violation[] = []
  if (componentsJson.style !== lock.style)
    out.push({
      rule: "shadcn-lock",
      file: "components.json",
      detail: `style '${componentsJson.style}' != locked '${lock.style}'`,
    })
  for (const [f, hash] of Object.entries(lock.files)) {
    const text = p.get(f)
    if (text === undefined)
      out.push({
        rule: "shadcn-lock",
        file: f,
        detail: "generated file is missing",
      })
    else if (createHash("sha256").update(text).digest("hex") !== hash) {
      out.push({
        rule: "shadcn-lock",
        file: f,
        detail:
          "edited after generation: re-add it with `npm run ui:add -- <name> --overwrite`",
      })
    }
  }
  for (const f of p.keys()) {
    if (isShadcnGenerated(f) && !(f in lock.files))
      out.push({
        rule: "shadcn-lock",
        file: f,
        detail:
          "not produced by the shadcn CLI (missing from shadcn.lock.json)",
      })
  }
  return out
}

export const ALL_CHECKS = {
  checkLayers,
  checkCycles,
  checkFeatureLayout,
  checkNaming,
  checkPureShadcn,
  checkDataAccess,
  checkApiLayer,
}
