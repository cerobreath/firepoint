import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { createAuditEntry } from "@/testing/data-generators"
import {
  FakeEventSource,
  installFakeEventSource,
} from "@/testing/mocks/event-source"
import { db, entraViewer, resetDb } from "@/testing/mocks/handlers"
import { server } from "@/testing/mocks/server"
import {
  act,
  fireEvent,
  renderApp,
  screen,
  waitFor,
  within,
} from "@/testing/test-utils"
import type { ReviewAuditEntry } from "@/types/api"

const requestedReviewUrls: URL[] = []
const recordReviewRequest = ({ request }: { request: Request }) => {
  const url = new URL(request.url)
  if (url.pathname === "/api/v1/reviews") requestedReviewUrls.push(url)
}

beforeEach(() => {
  resetDb()
  installFakeEventSource()
  requestedReviewUrls.length = 0
  server.events.on("request:start", recordReviewRequest)
})

afterEach(() => {
  server.events.removeListener("request:start", recordReviewRequest)
  vi.unstubAllGlobals()
})

const auditTable = () => screen.findByRole("table", { name: "Audit log" })

const bodyRows = async (count?: number) => {
  const table = await auditTable()
  await waitFor(() => {
    const rows = within(table).getAllByRole("row").length - 1
    if (count === undefined) expect(rows).toBeGreaterThan(0)
    else expect(rows).toBe(count)
  })
  return within(table).getAllByRole("row").slice(1)
}

const searchOf = (router: { state: { location: { search: string } } }) =>
  new URLSearchParams(router.state.location.search)

const appendReview = (over: Partial<ReviewAuditEntry> = {}) => {
  const last = db.audit[db.audit.length - 1]
  const entry = createAuditEntry({
    seq: last.seq + 1,
    at: "2026-11-28T15:01:00.000Z",
    candidate_key: last.candidate_key,
    candidate_rank: last.candidate_rank,
    actor: "Olena Kovalenko",
    from_status: "pending_review",
    to_status: "confirmed",
    ...over,
  })
  db.audit.push(entry)
  act(() =>
    FakeEventSource.latest().emit("candidate.reviewed", {
      candidate_key: entry.candidate_key,
      from: entry.from_status,
      to: entry.to_status,
      actor: entry.actor,
      revision: 9,
    })
  )
  return entry
}

describe("audit-view with audit-toolbar, audit-log, audit-table, status-glyph and verify-integrity", () => {
  it("lists entries newest first with time, operator, action, detection and reason", async () => {
    renderApp("/audit")
    const rows = await bodyRows(10)
    const cells = within(rows[0])
      .getAllByRole("cell")
      .map((cell) => cell.textContent)
    expect(cells).toEqual([
      "28 Nov 14:30",
      "System",
      "Rejected → To review",
      "#10",
      "New evidence after the rejection",
    ])
    expect(rows[1]).toHaveTextContent("Known activity · agricultural burning")
    expect(rows[2]).toHaveTextContent("—")
    expect(rows[9]).toHaveTextContent("Duplicate · same burn as #07")
    expect(
      screen.getByText("Entries cannot be edited or deleted.")
    ).toBeInTheDocument()
  })

  it("links a detection to the map route with the candidate selected", async () => {
    renderApp("/audit")
    await bodyRows(10)
    const link = screen.getAllByRole("link", {
      name: "Show detection #10 on the map",
    })[0]
    expect(link).toHaveAttribute(
      "href",
      `/?candidate=${db.audit[db.audit.length - 1].candidate_key}`
    )
  })

  it("filters by action chips in the URL and asks the server for one status", async () => {
    const { router } = renderApp("/audit")
    await bodyRows(10)
    await userEvent.click(screen.getByRole("button", { name: "Reject" }))
    await waitFor(() => expect(searchOf(router).get("actions")).toBe("reject"))
    const rows = await bodyRows(3)
    for (const row of rows)
      expect(row).toHaveTextContent("To review → Rejected")
    expect(
      requestedReviewUrls.some(
        (url) => url.searchParams.get("to_status") === "rejected"
      )
    ).toBe(true)
    await userEvent.click(screen.getByRole("button", { name: "System" }))
    await waitFor(() =>
      expect(searchOf(router).get("actions")).toBe("reject,system")
    )
    await bodyRows(6)
  })

  it("searches operator, detection and reason", async () => {
    const { router } = renderApp("/audit")
    await bodyRows(10)
    const search = screen.getByRole("searchbox", {
      name: "Search operator, detection or reason",
    })
    await userEvent.type(search, "olena")
    await waitFor(() => expect(searchOf(router).get("search")).toBe("olena"))
    await bodyRows(3)
    await userEvent.clear(search)
    await userEvent.type(search, "#08")
    const rows = await bodyRows(2)
    for (const row of rows) expect(row).toHaveTextContent("#08")
    await waitFor(() =>
      expect(
        requestedReviewUrls.some((url) => url.searchParams.has("candidate"))
      ).toBe(true)
    )
    await userEvent.clear(search)
    await userEvent.type(search, "agricultural")
    await bodyRows(1)
  })

  it("loads older entries page by page with the keyset cursor", async () => {
    const audit = Array.from({ length: 150 }, (_, index) =>
      createAuditEntry({
        seq: index + 1,
        at: new Date(Date.UTC(2026, 10, 20, 0, index)).toISOString(),
      })
    )
    resetDb({ audit })
    renderApp("/audit")
    await bodyRows(100)
    await userEvent.click(
      screen.getByRole("button", { name: "Load older entries" })
    )
    await bodyRows(150)
    expect(
      requestedReviewUrls.some((url) => url.searchParams.get("before") === "51")
    ).toBe(true)
    expect(
      screen.queryByRole("button", { name: "Load older entries" })
    ).not.toBeInTheDocument()
  })

  it("puts a new entry on top when the operator is at the top", async () => {
    renderApp("/audit")
    await bodyRows(10)
    appendReview()
    const rows = await bodyRows(11)
    expect(rows[0]).toHaveTextContent("28 Nov 15:01")
    expect(rows[0]).toHaveTextContent("Olena Kovalenko")
    expect(screen.queryByRole("button", { name: /new entr/ })).toBeNull()
  })

  it("holds new entries behind a pill while the operator is scrolled down", async () => {
    renderApp("/audit")
    await bodyRows(10)
    const scroller = screen.getByTestId("audit-scroller")
    const scrollTo = vi.fn()
    scroller.scrollTo = scrollTo
    Object.defineProperty(scroller, "scrollTop", {
      configurable: true,
      value: 320,
    })
    fireEvent.scroll(scroller)
    appendReview()
    const pill = await screen.findByRole("button", { name: "1 new entry" })
    expect((await bodyRows(10))[0]).toHaveTextContent("28 Nov 14:30")
    await userEvent.click(pill)
    expect(scrollTo).toHaveBeenCalledWith({ top: 0 })
    const rows = await bodyRows(11)
    expect(rows[0]).toHaveTextContent("28 Nov 15:01")
    expect(screen.queryByRole("button", { name: /new entr/ })).toBeNull()
  })

  it("verifies the hash chain and reports a break", async () => {
    renderApp("/audit")
    await bodyRows(10)
    await userEvent.click(
      screen.getByRole("button", { name: "Verify integrity" })
    )
    expect(
      await screen.findByText("Chain verified · 10 entries")
    ).toBeInTheDocument()
    db.auditBrokenAtSeq = 4
    await userEvent.click(
      screen.getByRole("button", { name: "Verify integrity" })
    )
    expect(
      await screen.findByText("Chain broken at entry #4")
    ).toBeInTheDocument()
  })

  it("hides the integrity check from read-only users", async () => {
    renderApp("/audit")
    db.session = entraViewer
    await bodyRows(10)
    expect(
      screen.queryByRole("button", { name: "Verify integrity" })
    ).not.toBeInTheDocument()
  })
})
