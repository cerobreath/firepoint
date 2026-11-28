// @vitest-environment node
import { readFileSync, readdirSync, statSync } from "node:fs"
import { join, relative } from "node:path"

import { ESLint } from "eslint"
import { beforeAll, describe, expect, it } from "vitest"

import {
  ALL_CHECKS,
  checkShadcnLock,
  type Project,
  type ShadcnLock,
  type Violation,
} from "./rules"

const ROOT = join(import.meta.dirname, "..")

function walk(dir: string, acc: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const abs = join(dir, name)
    if (statSync(abs).isDirectory()) walk(abs, acc)
    else acc.push(relative(ROOT, abs).split("\\").join("/"))
  }
  return acc
}

const load = (): Project =>
  new Map(
    walk(join(ROOT, "src")).map((f) => [f, readFileSync(join(ROOT, f), "utf8")])
  )
const fmt = (v: Violation[]) =>
  v.map((x) => `[${x.rule}] ${x.file}: ${x.detail}`).join("\n")

let project: Project
beforeAll(() => {
  project = load()
})

describe("bulletproof-react + pure shadcn: the real codebase", () => {
  it.each(Object.keys(ALL_CHECKS))("%s finds no violations", (name) => {
    const v = ALL_CHECKS[name as keyof typeof ALL_CHECKS](project)
    expect(v, fmt(v)).toEqual([])
  })

  it("every shadcn file is byte-identical to the CLI output", () => {
    const lock = JSON.parse(
      readFileSync(join(ROOT, "shadcn.lock.json"), "utf8")
    ) as ShadcnLock
    const cj = JSON.parse(readFileSync(join(ROOT, "components.json"), "utf8"))
    const v = checkShadcnLock(project, lock, cj)
    expect(v, fmt(v)).toEqual([])
  })

  it("has the bulletproof skeleton", () => {
    for (const f of [
      "src/app/index.tsx",
      "src/app/provider.tsx",
      "src/app/router.tsx",
      "src/lib/api-client.ts",
      "src/lib/react-query.ts",
      "src/config/env.ts",
      "src/config/paths.ts",
      "src/types/api.ts",
      "src/testing/setup-tests.ts",
      "src/testing/test-utils.tsx",
    ]) {
      expect(project.has(f), `${f} is missing`).toBe(true)
    }
    expect(
      [...project.keys()].some((f) => f.startsWith("src/features/")),
      "no features"
    ).toBe(true)
  })

  it("every feature component is covered by an integration test somewhere", () => {
    const comps = [...project.keys()].filter((f) =>
      /^src\/features\/[^/]+\/components\/[^/]+\.tsx$/.test(f)
    )
    const tests = [...project.entries()]
      .filter(([f]) => /\.test\.tsx?$/.test(f))
      .map(([, src]) => src)
      .join("\n")
    const untested = comps.filter(
      (f) =>
        !tests.includes(f.replace(/^src\//, "@/").replace(/\.tsx$/, "")) &&
        !tests.includes(
          f
            .split("/")
            .pop()!
            .replace(/\.tsx$/, "")
        )
    )
    expect(untested, `untested components:\n${untested.join("\n")}`).toEqual([])
  })
})

describe("guards: the rules cannot be quietly disabled", () => {
  const generated = [
    "src/components/ui/",
    "src/components/theme-provider.tsx",
    "src/hooks/use-mobile.ts",
    "src/lib/utils.ts",
  ]

  it("prettier never reformats shadcn output", () => {
    const ignore = readFileSync(join(ROOT, ".prettierignore"), "utf8")
    for (const g of generated)
      expect(ignore, `.prettierignore must list ${g}`).toContain(g)
  })

  it("no eslint-disable comments in app code", () => {
    const offenders = [...project.entries()].filter(
      ([f, src]) =>
        !f.startsWith("src/components/ui/") &&
        f !== "src/lib/react-query.ts" &&
        /eslint-disable/.test(src)
    )
    expect(offenders.map(([f]) => f)).toEqual([])
  })

  it("no @ts-ignore / @ts-nocheck in app code", () => {
    const offenders = [...project.entries()].filter(([, src]) =>
      /@ts-(ignore|nocheck)/.test(src)
    )
    expect(offenders.map(([f]) => f)).toEqual([])
  })

  it("components are added only through the CLI script", () => {
    const pkg = JSON.parse(readFileSync(join(ROOT, "package.json"), "utf8"))
    expect(pkg.scripts["ui:add"]).toBe("node scripts/ui-add.mjs")
    const script = readFileSync(join(ROOT, "scripts/ui-add.mjs"), "utf8")
    expect(script).toMatch(/\["shadcn", "add"/)
    expect(script).toMatch(/scripts\/shadcn-lock\.mjs/)
  })
})

describe("ESLint enforces the same contract (second, independent layer)", () => {
  const eslint = new ESLint({ cwd: ROOT })
  const lintAs = async (filePath: string, code: string) => {
    const [res] = await eslint.lintText(code, {
      filePath: join(ROOT, filePath),
    })
    return res.messages.map((m) => m.ruleId)
  }

  it.each([
    [
      "cross-feature",
      "src/features/map/components/situation-map.tsx",
      `import { CandidateQueue } from "@/features/candidates/components/candidate-queue"\nexport const x = CandidateQueue`,
      "import-x/no-restricted-paths",
    ],
    [
      "feature -> app",
      "src/features/candidates/components/candidate-queue.tsx",
      `import { App } from "@/app/index"\nexport const x = App`,
      "import-x/no-restricted-paths",
    ],
    [
      "shared -> feature",
      "src/lib/api-client.ts",
      `import { CandidateQueue } from "@/features/candidates/components/candidate-queue"\nexport const x = CandidateQueue`,
      "import-x/no-restricted-paths",
    ],
    [
      "prod -> testing",
      "src/features/candidates/components/candidate-queue.tsx",
      `import { renderApp } from "@/testing/test-utils"\nexport const x = renderApp`,
      "import-x/no-restricted-paths",
    ],
    [
      "PascalCase file",
      "src/features/candidates/components/CandidateQueue.tsx",
      `export const x = 1`,
      "check-file/filename-naming-convention",
    ],
    [
      "raw button",
      "src/features/candidates/components/candidate-queue.tsx",
      `export const X = () => <button>x</button>`,
      "no-restricted-syntax",
    ],
    [
      "role on div",
      "src/app/routes/dashboard.tsx",
      `export const X = () => <div role="listbox" />`,
      "no-restricted-syntax",
    ],
    [
      "fetch in a component",
      "src/features/candidates/components/candidate-queue.tsx",
      `export const X = () => fetch("/x")`,
      "no-restricted-syntax",
    ],
    [
      "direct radix",
      "src/app/routes/dashboard.tsx",
      `import { Dialog } from "radix-ui"\nexport const x = Dialog`,
      "no-restricted-imports",
    ],
    [
      "other UI kit",
      "src/app/routes/dashboard.tsx",
      `import { Button } from "@mui/material"\nexport const x = Button`,
      "no-restricted-imports",
    ],
  ])(
    "catches %s",
    async (_n, file, code, rule) => {
      expect(await lintAs(file, code)).toContain(rule)
    },
    30_000
  )

  it("the whole project lints clean with zero warnings", async () => {
    const results = await eslint.lintFiles([
      "src/**/*.{ts,tsx}",
      "architecture/**/*.ts",
    ])
    const problems = results.flatMap((r) =>
      r.messages.map(
        (m) =>
          `${relative(ROOT, r.filePath)}:${m.line} ${m.ruleId} ${m.message}`
      )
    )
    expect(problems.join("\n")).toBe("")
  }, 120_000)
})
