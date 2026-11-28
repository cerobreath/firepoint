import { describe, expect, it } from "vitest"

import {
  createAuditEntry,
  createPassabilityAuditEntry,
} from "@/testing/data-generators"
import { auditPageSchema } from "@/types/api"

import {
  actionOf,
  actionText,
  matchesActions,
  serverFiltersOf,
} from "../audit-entries"

describe("passability in the audit log", () => {
  it("parses review and passability entries from one page", () => {
    const page = auditPageSchema.parse({
      items: [
        { ...createPassabilityAuditEntry({ seq: 2 }) },
        { ...createAuditEntry({ seq: 1 }), event_type: "review" },
      ],
      next_before: null,
    })
    expect(page.items.map((item) => item.event_type)).toEqual([
      "passability",
      "review",
    ])
  })

  it("rejects a passability entry carrying a review status", () => {
    expect(() =>
      auditPageSchema.parse({
        items: [
          {
            ...createPassabilityAuditEntry(),
            to_status: "confirmed",
          },
        ],
        next_before: null,
      })
    ).toThrow()
  })

  it("names the action as access with graded states", () => {
    const entry = createPassabilityAuditEntry({
      from_status: "passable",
      to_status: "passable_with_difficulties",
    })
    expect(actionOf(entry)).toBe("access")
    expect(actionText(entry)).toBe(
      "Access: Passable → Passable with difficulties"
    )
    expect(matchesActions(entry, ["access"])).toBe(true)
    expect(matchesActions(createAuditEntry(), ["access"])).toBe(false)
  })

  it("filters the server query by event type", () => {
    expect(serverFiltersOf(["access"])).toEqual({ eventType: "passability" })
  })
})
