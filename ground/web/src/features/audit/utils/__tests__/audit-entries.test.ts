import { describe, expect, it } from "vitest"

import { createAuditEntry } from "@/testing/data-generators"

import {
  actionOf,
  dedupeBySeq,
  matchesSearch,
  parseReason,
  serverFiltersOf,
} from "../audit-entries"

describe("parseReason", () => {
  it.each([
    [
      "Known activity: agricultural burning",
      "Known activity",
      "agricultural burning",
    ],
    ["Insufficient evidence", "Insufficient evidence", null],
    ["Duplicate: ", "Duplicate", null],
    [
      "Not a strike: smoke: from a field",
      "Not a strike",
      "smoke: from a field",
    ],
  ])("splits %j into reason and note", (note, reason, rest) => {
    expect(parseReason(createAuditEntry({ note }))).toEqual({
      reason,
      note: rest,
    })
  })

  it("returns nothing for an empty note and explains a system reopen", () => {
    expect(parseReason(createAuditEntry({ note: "  " }))).toBeNull()
    expect(
      parseReason(
        createAuditEntry({
          actor: "system",
          from_status: "rejected",
          to_status: "pending_review",
          note: null,
        })
      )
    ).toEqual({ reason: "New evidence after the rejection", note: null })
  })
})

describe("audit filters", () => {
  it("classifies actions and narrows the server query for a single chip", () => {
    expect(actionOf(createAuditEntry({ to_status: "rejected" }))).toBe("reject")
    expect(actionOf(createAuditEntry({ to_status: "pending_review" }))).toBe(
      "reopen"
    )
    expect(actionOf(createAuditEntry({ actor: "system" }))).toBe("system")
    expect(serverFiltersOf(["confirm"])).toEqual({ toStatus: "confirmed" })
    expect(serverFiltersOf(["system"])).toEqual({ actor: "system" })
    expect(serverFiltersOf(["confirm", "reject"])).toEqual({})
  })

  it("matches a detection query by rank only", () => {
    const entry = createAuditEntry({ actor: "Denys Lysenok" })
    expect(matchesSearch(entry, "#2", "#02")).toBe(true)
    expect(matchesSearch(entry, "#12", "#02")).toBe(false)
    expect(matchesSearch(entry, "lysenok", "#02")).toBe(true)
  })

  it("drops entries repeated across refetched pages", () => {
    const entries = [1, 2, 2, 3].map((seq) => createAuditEntry({ seq }))
    expect(dedupeBySeq(entries).map((entry) => entry.seq)).toEqual([1, 2, 3])
  })
})
