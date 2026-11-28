import { createHash } from "node:crypto"
import { readFileSync, readdirSync, writeFileSync } from "node:fs"
import { join } from "node:path"

export const GENERATED = [
  "src/components/ui",
  "src/components/theme-provider.tsx",
  "src/hooks/use-mobile.ts",
  "src/lib/utils.ts",
]
export const LOCK = "shadcn.lock.json"

export function listGenerated(root = ".") {
  const out = []
  for (const p of GENERATED) {
    const abs = join(root, p)
    if (p.endsWith(".ts") || p.endsWith(".tsx")) out.push(p)
    else for (const f of readdirSync(abs).sort()) out.push(`${p}/${f}`)
  }
  return out
}

export function hashFile(path) {
  return createHash("sha256").update(readFileSync(path)).digest("hex")
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const files = Object.fromEntries(listGenerated().map((f) => [f, hashFile(f)]))
  const components = JSON.parse(readFileSync("components.json", "utf8")).style
  const registryItems = readdirSync("src/components/ui")
    .filter((f) => f.endsWith(".tsx"))
    .map((f) => f.replace(/\.tsx$/, ""))
    .sort()
  writeFileSync(LOCK, JSON.stringify({ style: components, registryItems, files }, null, 2) + "\n")
  console.log(`locked ${Object.keys(files).length} shadcn files`)
}
