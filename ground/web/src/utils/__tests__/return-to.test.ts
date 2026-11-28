import { describe, expect, it } from "vitest"

import { safeReturnTo } from "@/utils/return-to"

describe("safeReturnTo", () => {
  it.each([
    ["/", "/"],
    ["/?filter=all", "/?filter=all"],
    ["/?candidate=1#map", "/?candidate=1#map"],
  ])("keeps the relative path %s", (raw, expected) => {
    expect(safeReturnTo(raw)).toBe(expected)
  })

  it.each([
    null,
    "",
    "dashboard",
    "https://evil.example/",
    "//evil.example",
    "/\\evil.example",
    "/\t/evil.example",
    "javascript:alert(1)",
    "/sign-in",
    "/sign-in?return_to=/",
  ])("rejects %s", (raw) => {
    expect(safeReturnTo(raw)).toBeNull()
  })
})
