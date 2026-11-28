// @vitest-environment node
import { execFileSync } from "node:child_process"
import { readFileSync } from "node:fs"
import { join } from "node:path"

import { describe, expect, it } from "vitest"

const ROOT = join(import.meta.dirname, "..")
const lock = JSON.parse(
  readFileSync(join(ROOT, "shadcn.lock.json"), "utf8")
) as { registryItems: string[] }

describe("shadcn registry", () => {
  it("every installed component is identical to the registry version", () => {
    const out = execFileSync(
      "npx",
      ["shadcn", "add", ...lock.registryItems, "--dry-run"],
      {
        cwd: ROOT,
        encoding: "utf8",
        stdio: ["ignore", "pipe", "pipe"],
        env: { ...process.env, NO_COLOR: "1", FORCE_COLOR: "0" },
        timeout: 120_000,
      }
    )
    const files = [
      ...out.matchAll(/^│[ \t]+([=~+])[ \t]+(src\/\S+)[ \t]+(.+)$/gm),
    ].map(([, mark, file, state]) => ({ mark, file, state: state.trim() }))
    expect(files.length, out).toBeGreaterThanOrEqual(lock.registryItems.length)
    const drift = files.filter(
      (f) => f.mark !== "=" || !f.state.startsWith("skip")
    )
    expect(
      drift.map((f) => `${f.file}: ${f.state}`).join("\n"),
      "differs from the shadcn registry"
    ).toBe("")
  }, 180_000)
})
