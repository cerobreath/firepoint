import { describe, expect, it } from "vitest"

import { authKeys } from "../auth/keys"
import { candidateKeys } from "../candidates/keys"
import { deviceKeys } from "../devices/keys"
import { feedKeys } from "../feeds/keys"
import { reviewKeys } from "../reviews/keys"
import { statsKeys } from "../stats/keys"
import { surfaceKeys } from "../surface/keys"

const startsWith = (key: readonly unknown[], prefix: readonly unknown[]) =>
  prefix.every((part, index) => key[index] === part)

describe("query key factories", () => {
  it("nests candidate lists and details under one prefix", () => {
    const list = candidateKeys.list({ status: "confirmed", limit: 50 })
    const detail = candidateKeys.detail("abc")
    expect(list).toEqual([
      "candidates",
      "list",
      { status: "confirmed", limit: 50 },
    ])
    expect(detail).toEqual(["candidates", "detail", "abc"])
    for (const key of [list, detail])
      expect(startsWith(key, candidateKeys.all)).toBe(true)
    expect(startsWith(list, candidateKeys.lists())).toBe(true)
    expect(startsWith(detail, candidateKeys.lists())).toBe(false)
  })

  it("nests the audit feed and its head under reviews", () => {
    const list = reviewKeys.list({ actor: "system" })
    expect(list).toEqual(["reviews", "list", { actor: "system" }])
    expect(reviewKeys.head()).toEqual(["reviews", "head"])
    expect(startsWith(reviewKeys.head(), reviewKeys.all)).toBe(true)
    expect(startsWith(list, reviewKeys.lists())).toBe(true)
  })

  it("keeps one root per resource", () => {
    expect(surfaceKeys.detail({ minP: 0.05 })).toEqual([
      "surface",
      { minP: 0.05 },
    ])
    expect(feedKeys.all).toEqual(["feeds"])
    expect(deviceKeys.all).toEqual(["devices"])
    expect(statsKeys.all).toEqual(["stats"])
    expect(authKeys.config).toEqual(["auth-config"])
  })

  it("separates whoami per credential without storing the whole token", () => {
    const token = authKeys.whoami("operator-token-123456")
    expect(token).toEqual(["whoami", "token", "123456"])
    expect(authKeys.whoami(null)).toEqual(["whoami", "session", null])
    expect(startsWith(token, authKeys.whoamiRoot)).toBe(true)
  })
})
