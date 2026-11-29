import { describe, expect, it } from "vitest"

import { kyivSeed } from "@/testing/mocks/kyiv-fixtures"
import type { Candidate } from "@/types/api"

import {
  buildQueueEntries,
  formatRange,
  formatUncertainty,
  groupBySite,
  matchesQuery,
  navigableItems,
  roundHalfEven,
  sortEntries,
  stepSelection,
  summarize,
} from "../queue-entries"

const kyiv = (): Candidate[] =>
  kyivSeed().candidates.filter((candidate) => candidate.properties.active)

const byRank = (candidates: Candidate[], rank: number) =>
  candidates.find((candidate) => candidate.properties.rank === rank)!

const ranksOf = (candidates: Candidate[]) =>
  buildQueueEntries(candidates, { filter: "all", sort: "score", query: "" })

describe("queue grouping", () => {
  it("folds the four site D detections into one group led by #06", () => {
    const entries = groupBySite(kyiv())
    const groups = entries.filter((entry) => entry.kind === "group")
    expect(groups).toHaveLength(1)
    const [group] = groups
    expect(group.kind === "group" && group.site).toBe(
      "Transport site D (synthetic)"
    )
    expect(
      group.kind === "group" && group.members.map((m) => m.properties.rank)
    ).toEqual([6, 7, 9, 11])
    expect(entries).toHaveLength(8)
  })

  it("summarises a group with max score, widest range, newest age and ±1 km", () => {
    const group = groupBySite(kyiv()).find((entry) => entry.kind === "group")!
    const summary = summarize(group)
    expect(summary.rank).toBe(6)
    expect(summary.count).toBe(4)
    expect(roundHalfEven(summary.score)).toBe(17)
    expect(formatRange(summary.range!)).toBe("10–18")
    expect(summary.lastObserved).toBe("2026-11-10T00:00:00+00:00")
    expect(formatUncertainty(summary.uncertaintyM)).toBe("±1 km")
  })

  it("keeps a lone named site as a single row", () => {
    const single = groupBySite([byRank(kyiv(), 6), byRank(kyiv(), 1)])
    expect(single.every((entry) => entry.kind === "single")).toBe(true)
  })

  it("titles untitled sites by their coordinates", () => {
    const entry = groupBySite([byRank(kyiv(), 4)])[0]
    expect(summarize(entry)).toMatchObject({
      title: "50.1349, 31.8726",
      named: false,
    })
  })
})

describe("queue numbers", () => {
  it("rounds half to even like the Figma data", () => {
    expect(roundHalfEven(10.5)).toBe(10)
    expect(roundHalfEven(11.5)).toBe(12)
    expect(roundHalfEven(38.5)).toBe(38)
    expect(roundHalfEven(34.7)).toBe(35)
  })

  it("renders the 80 % ranges of the Figma rows", () => {
    const candidates = kyiv()
    const range = (rank: number) =>
      formatRange(
        summarize({
          kind: "single",
          key: "k",
          candidate: byRank(candidates, rank),
        }).range!
      )
    expect(range(1)).toBe("85–100")
    expect(range(2)).toBe("24–100")
    expect(range(3)).toBe("35–80")
    expect(range(8)).toBe("10–14")
    expect(range(10)).toBe("7–12")
  })
})

describe("queue sorting", () => {
  it("orders by score with the group in its score position", () => {
    const order = ranksOf(kyiv()).map((entry) => summarize(entry).rank)
    expect(order).toEqual([1, 2, 3, 4, 5, 6, 8, 10])
  })

  it("orders by newest observation", () => {
    const entries = sortEntries(groupBySite(kyiv()), "newest")
    expect(entries.map((entry) => summarize(entry).rank)).toEqual([
      4, 10, 8, 6, 3, 5, 2, 1,
    ])
  })
})

describe("queue tabs and search", () => {
  it("filters by tab status", () => {
    const candidates = kyiv()
    byRank(candidates, 2).properties.status = "confirmed"
    const pending = buildQueueEntries(candidates, {
      filter: "pending_review",
      sort: "score",
      query: "",
    })
    const confirmed = buildQueueEntries(candidates, {
      filter: "confirmed",
      sort: "score",
      query: "",
    })
    expect(pending.map((entry) => summarize(entry).rank)).not.toContain(2)
    expect(confirmed.map((entry) => summarize(entry).rank)).toEqual([2])
  })

  it.each([
    ["#04", 4, true],
    ["04", 4, true],
    ["4", 4, true],
    ["#4", 1, false],
    ["energy site a", 1, true],
    ["Transport site D", 6, true],
    ["50.1349", 4, true],
    ["50.1349, 31.87", 4, true],
    ["31.8726", 4, true],
    ["36UUA", 1, true],
    ["36U UA 333", 1, true],
    ["35T", 1, false],
  ])("query %s matches #%i: %s", (query, rank, expected) => {
    expect(matchesQuery(byRank(kyiv(), rank), query)).toBe(expected)
  })
})

describe("keyboard navigation model", () => {
  it("steps through rows and treats a collapsed group as one row", () => {
    const entries = ranksOf(kyiv())
    const items = navigableItems(entries, new Set())
    expect(items).toHaveLength(8)
    const groupItem = items[5]
    expect(groupItem.memberKeys).toHaveLength(4)
    const seventh = byRank(kyiv(), 7).id
    expect(stepSelection(items, seventh, 1)?.candidateKey).toBe(
      byRank(kyiv(), 8).id
    )
    expect(stepSelection(items, null, 1)).toBe(items[0])
    expect(stepSelection(items, items[0].candidateKey, -1)).toBe(items[0])
  })

  it("walks into an expanded group's members", () => {
    const entries = ranksOf(kyiv())
    const groupKey = entries[5].key
    const items = navigableItems(entries, new Set([groupKey]))
    expect(items).toHaveLength(11)
    expect(stepSelection(items, byRank(kyiv(), 5).id, 1)?.candidateKey).toBe(
      byRank(kyiv(), 6).id
    )
  })
})
