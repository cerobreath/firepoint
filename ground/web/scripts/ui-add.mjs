import { execFileSync } from "node:child_process"

const names = process.argv.slice(2)
if (names.length === 0) {
  console.error("usage: npm run ui:add -- <component> [...]")
  process.exit(2)
}
execFileSync("npx", ["shadcn", "add", "-y", "--overwrite", ...names], { stdio: "inherit" })
execFileSync("node", ["scripts/shadcn-lock.mjs"], { stdio: "inherit" })
