// @vitest-environment node
import { createHash } from "node:crypto"

import { describe, expect, it } from "vitest"

import {
  checkApiLayer,
  checkCycles,
  checkDataAccess,
  checkFeatureLayout,
  checkLayers,
  checkNaming,
  checkPureShadcn,
  checkShadcnLock,
  type Project,
} from "./rules"

const project = (files: Record<string, string>): Project =>
  new Map(Object.entries(files))
const rules = (v: { rule: string }[]) => v.map((x) => x.rule)

const UI = {
  "src/components/ui/button.tsx": `import { cn } from "@/lib/utils"\nexport const Button = () => null`,
  "src/lib/utils.ts": `export const cn = (...a: string[]) => a.join(" ")`,
}

describe("checkLayers (bulletproof unidirectional flow)", () => {
  it("allows shared -> features -> app", () => {
    const p = project({
      ...UI,
      "src/types/api.ts": `export type X = 1`,
      "src/lib/api-client.ts": `import type { X } from "@/types/api"\nexport const api = 1`,
      "src/features/candidates/api/get-candidates.ts": `import { api } from "@/lib/api-client"`,
      "src/features/candidates/components/candidate-queue.tsx": `import { Button } from "@/components/ui/button"\nimport { x } from "../api/get-candidates"`,
      "src/app/routes/dashboard.tsx": `import { Q } from "@/features/candidates/components/candidate-queue"`,
      "src/main.tsx": `import { App } from "@/app"\nimport "./index.css"`,
      "src/index.css": "",
      "src/app/index.tsx": `export const App = 1`,
    })
    expect(checkLayers(p)).toEqual([])
  })

  it.each([
    [
      "cross-feature import",
      "src/features/map/components/m.tsx",
      `import { a } from "@/features/candidates/api/get-candidates"`,
    ],
    [
      "feature imports app",
      "src/features/map/components/m.tsx",
      `import { a } from "@/app/index"`,
    ],
    [
      "shared imports feature",
      "src/lib/x.ts",
      `import { a } from "@/features/candidates/api/get-candidates"`,
    ],
    [
      "shared imports app",
      "src/hooks/use-x.ts",
      `import { a } from "@/app/index"`,
    ],
    [
      "config imports feature (hole closed vs upstream)",
      "src/config/paths.ts",
      `import { a } from "@/features/candidates/api/get-candidates"`,
    ],
    [
      "types import feature",
      "src/types/api.ts",
      `import type { a } from "@/features/candidates/api/get-candidates"`,
    ],
    [
      "production code imports testing",
      "src/features/map/components/m.tsx",
      `import { r } from "@/testing/test-utils"`,
    ],
    [
      "shadcn imports app code",
      "src/components/ui/card.tsx",
      `import { a } from "@/features/candidates/api/get-candidates"`,
    ],
    [
      "relative path escaping the feature",
      "src/features/map/components/m.tsx",
      `import { a } from "../../candidates/api/get-candidates"`,
    ],
    [
      "dynamic import across features",
      "src/features/map/components/m.tsx",
      `const m = import("@/features/candidates/api/get-candidates")`,
    ],
    [
      "re-export across features",
      "src/features/map/api/get-map.ts",
      `export { a } from "@/features/candidates/api/get-candidates"`,
    ],
  ])("rejects %s", (_name, file, src) => {
    const p = project({
      ...UI,
      "src/features/candidates/api/get-candidates.ts": `export const a = 1`,
      "src/app/index.tsx": `export const a = 1`,
      "src/testing/test-utils.tsx": `export const r = 1`,
      [file]: src,
    })
    expect(rules(checkLayers(p))).toContain("layer")
  })

  it("lets tests use src/testing", () => {
    const p = project({
      "src/testing/test-utils.tsx": `export const r = 1`,
      "src/features/map/components/__tests__/m.test.tsx": `import { r } from "@/testing/test-utils"`,
    })
    expect(checkLayers(p)).toEqual([])
  })

  it("flags imports that resolve to nothing", () => {
    expect(
      rules(
        checkLayers(
          project({ "src/app/index.tsx": `import { a } from "@/lib/missing"` })
        )
      )
    ).toEqual(["unresolved-import"])
  })
})

describe("checkCycles", () => {
  it("finds a 3-file cycle and ignores type-only edges", () => {
    const p = project({
      "src/lib/a.ts": `import { b } from "./b"`,
      "src/lib/b.ts": `import { c } from "./c"`,
      "src/lib/c.ts": `import { a } from "./a"`,
      "src/lib/d.ts": `import type { e } from "./e"`,
      "src/lib/e.ts": `import type { d } from "./d"`,
    })
    const v = checkCycles(p)
    expect(v).toHaveLength(1)
    expect(v[0].detail).toBe("src/lib/a.ts -> src/lib/b.ts -> src/lib/c.ts")
  })
})

describe("checkFeatureLayout", () => {
  it.each([
    ["file at feature root", "src/features/map/map.tsx", "feature-layout"],
    ["unknown subfolder", "src/features/map/widgets/x.tsx", "feature-layout"],
    ["barrel file", "src/features/map/components/index.ts", "no-barrel"],
  ])("rejects %s", (_n, file, rule) => {
    expect(rules(checkFeatureLayout(project({ [file]: "" })))).toContain(rule)
  })
  it("accepts api/components/hooks/stores/types/utils", () => {
    const p = project(
      Object.fromEntries(
        ["api", "components", "hooks", "stores", "types", "utils"].map((d) => [
          `src/features/map/${d}/x-y.ts`,
          "",
        ])
      )
    )
    expect(checkFeatureLayout(p)).toEqual([])
  })
})

describe("checkNaming (kebab-case)", () => {
  it.each([
    "src/features/map/components/SituationMap.tsx",
    "src/features/Map/api/get-x.ts",
    "src/lib/apiClient.ts",
    "src/app/routes/not_found.tsx",
  ])("rejects %s", (f) => {
    expect(rules(checkNaming(project({ [f]: "" })))).toContain("naming")
  })
  it("accepts kebab-case, middle extensions and __tests__", () => {
    expect(
      checkNaming(
        project({
          "src/features/map/components/__tests__/situation-map.test.tsx": "",
          "src/lib/api-client.ts": "",
        })
      )
    ).toEqual([])
  })
})

describe("checkPureShadcn", () => {
  it.each([
    [
      "raw <button>",
      `export const X = () => <button onClick={() => 1}>x</button>`,
    ],
    ["raw <input />", `export const X = () => <input />`],
    ["raw <dialog>", `export const X = () => <dialog open />`],
    ["raw <a>", `export const X = () => <a href="/x">x</a>`],
    ["role= on a div", `export const X = () => <div role="listbox" />`],
  ])("rejects %s in feature code", (_n, src) => {
    expect(
      rules(
        checkPureShadcn(project({ "src/features/map/components/x.tsx": src }))
      )
    ).toContain("hand-rolled")
  })

  it.each(["radix-ui", "@radix-ui/react-dialog"])(
    "rejects direct %s outside shadcn",
    (spec) => {
      expect(
        rules(
          checkPureShadcn(
            project({ "src/app/routes/x.tsx": `import * as D from "${spec}"` })
          )
        )
      ).toContain("radix-direct")
    }
  )

  it.each([
    "@mui/material",
    "antd",
    "@chakra-ui/react",
    "@headlessui/react",
    "@ui-sdk/react/select",
    "@mantine/core",
  ])("rejects UI kit %s", (spec) => {
    expect(
      rules(
        checkPureShadcn(
          project({ "src/app/routes/x.tsx": `import { X } from "${spec}"` })
        )
      )
    ).toContain("ui-kit")
  })

  it("rejects custom shared components", () => {
    expect(
      rules(
        checkPureShadcn(
          project({ "src/components/layouts/shell.tsx": "export const S = 1" })
        )
      )
    ).toContain("custom-shared-component")
  })

  it("lets shadcn output use raw elements and radix, and features compose shadcn", () => {
    const p = project({
      "src/components/ui/button.tsx": `import { Slot } from "radix-ui"\nexport const B = () => <button role="tab" />`,
      "src/features/map/components/x.tsx": `import { Button } from "@/components/ui/button"\nexport const X = () => <div className="p-2"><Button>ok</Button></div>`,
    })
    expect(checkPureShadcn(p)).toEqual([])
  })
})

describe("checkDataAccess", () => {
  it.each([
    [
      "fetch in a component",
      "src/features/map/components/x.tsx",
      `export const X = () => { fetch("/api") ; return null }`,
    ],
    ["axios in app", "src/app/routes/x.tsx", `import axios from "axios"`],
    [
      "EventSource in a feature",
      "src/features/map/hooks/use-x.ts",
      `export const s = new EventSource("/s")`,
    ],
    [
      "api client in a feature component",
      "src/features/map/components/x.tsx",
      `import { api } from "@/lib/api-client"`,
    ],
  ])("rejects %s", (_n, f, src) => {
    expect(rules(checkDataAccess(project({ [f]: src })))).toContain(
      "data-access"
    )
  })
  it("allows network code in src/lib and the api client in features/*/api", () => {
    const p = project({
      "src/lib/api-client.ts": `import Axios from "axios"\nexport const api = Axios.create()`,
      "src/lib/event-stream.ts": `export const s = () => new EventSource("/s")`,
      "src/features/map/api/get-map.ts": `import { api } from "@/lib/api-client"`,
    })
    expect(checkDataAccess(p)).toEqual([])
  })
})

describe("checkApiLayer (bulletproof query/mutation shape)", () => {
  const goodQuery = `import { queryOptions, useQuery } from "@tanstack/react-query"
import { api } from "@/lib/api-client"
export const getCandidates = () => api.get("/c")
export const getCandidatesQueryOptions = () => queryOptions({ queryKey: ["c"], queryFn: getCandidates })
export const useCandidates = () => useQuery(getCandidatesQueryOptions())`
  const goodMutation = `import { useMutation } from "@tanstack/react-query"
import { z } from "zod"
import { api } from "@/lib/api-client"
export const reviewCandidateInputSchema = z.object({})
export const reviewCandidate = () => api.post("/r")
export const useReviewCandidate = () => useMutation({ mutationFn: reviewCandidate })`

  it("accepts the canonical shapes", () => {
    expect(
      checkApiLayer(
        project({
          "src/features/c/api/get-candidates.ts": goodQuery,
          "src/features/c/api/review-candidate.ts": goodMutation,
          "src/lib/api/c/get-candidates.ts": goodQuery,
          "src/lib/api/c/keys.ts": `export const candidateKeys = { all: ["c"] as const }`,
          "src/lib/api/r/get-reviews.ts": goodQuery
            .replace(/getCandidates/g, "getReviews")
            .replace(/useCandidates/g, "useReviews")
            .replace("queryOptions({", "infiniteQueryOptions({"),
        })
      )
    ).toEqual([])
  })
  it.each([
    ["bad file name", "src/features/c/api/candidates.ts", goodQuery],
    [
      "query without QueryOptions",
      "src/features/c/api/get-candidates.ts",
      goodQuery.replace(/export const getCandidatesQueryOptions.*\n/, ""),
    ],
    [
      "query without hook",
      "src/features/c/api/get-candidates.ts",
      goodQuery.replace(/export const useCandidates.*/, ""),
    ],
    [
      "query bypassing the api client",
      "src/features/c/api/get-candidates.ts",
      goodQuery.replace(
        `import { api } from "@/lib/api-client"`,
        "const api = { get: (u: string) => u }"
      ),
    ],
    [
      "mutation without input schema",
      "src/features/c/api/review-candidate.ts",
      goodMutation.replace(/reviewCandidateInputSchema/, "schema"),
    ],
    [
      "mutation without useMutation",
      "src/features/c/api/review-candidate.ts",
      goodMutation.replace(
        "useMutation({ mutationFn: reviewCandidate })",
        "null"
      ),
    ],
    [
      "shared api file with a bad name",
      "src/lib/api/c/candidates.ts",
      goodQuery,
    ],
    [
      "keys.ts without a key factory",
      "src/lib/api/c/keys.ts",
      `export const all = ["c"]`,
    ],
  ])("rejects %s", (_n, f, src) => {
    expect(rules(checkApiLayer(project({ [f]: src })))).toContain("api-layer")
  })
})

describe("checkShadcnLock", () => {
  const lock = {
    style: "radix-nova",
    registryItems: ["button"],
    files: { "src/components/ui/button.tsx": "" },
  }
  const sha = (s: string) => createHash("sha256").update(s).digest("hex")
  const src = "export const Button = 1\n"
  lock.files["src/components/ui/button.tsx"] = sha(src)

  it("passes for untouched output", () => {
    expect(
      checkShadcnLock(project({ "src/components/ui/button.tsx": src }), lock, {
        style: "radix-nova",
      })
    ).toEqual([])
  })
  it.each([
    [
      "an edited component",
      { "src/components/ui/button.tsx": src + "// tweak\n" },
      { style: "radix-nova" },
    ],
    [
      "a hand-made file in components/ui",
      {
        "src/components/ui/button.tsx": src,
        "src/components/ui/fancy.tsx": "",
      },
      { style: "radix-nova" },
    ],
    ["a deleted component", {}, { style: "radix-nova" }],
    [
      "a changed style",
      { "src/components/ui/button.tsx": src },
      { style: "new-york" },
    ],
  ])("rejects %s", (_n, files, cj) => {
    expect(
      rules(checkShadcnLock(project(files as Record<string, string>), lock, cj))
    ).toContain("shadcn-lock")
  })
})
