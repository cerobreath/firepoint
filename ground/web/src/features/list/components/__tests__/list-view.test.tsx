import userEvent from "@testing-library/user-event"
import { delay, http } from "msw"
import { beforeEach, describe, expect, it } from "vitest"

import { MAP_VIEWPORT_STORAGE_KEY } from "@/lib/map-viewport"
import { resetDb } from "@/testing/mocks/handlers"
import { server } from "@/testing/mocks/server"
import { renderApp, screen, waitFor, within } from "@/testing/test-utils"

beforeEach(() => {
  resetDb()
  sessionStorage.clear()
})

const detectionsTable = () => screen.findByRole("table", { name: "Detections" })

const bodyRows = async () => {
  const table = await detectionsTable()
  await waitFor(() =>
    expect(within(table).getAllByRole("row").length).toBeGreaterThan(1)
  )
  return within(table).getAllByRole("row").slice(1)
}

const rankColumn = async () =>
  (await bodyRows()).map(
    (row) => within(row).getAllByRole("cell")[0].textContent
  )

const searchOf = (router: { state: { location: { search: string } } }) =>
  new URLSearchParams(router.state.location.search)

describe("list-view with list-toolbar, detections-table, sensor-glyph and status-glyph", () => {
  it("lists every detection as a row, score first, with tab counts", async () => {
    renderApp("/list")
    expect(await rankColumn()).toEqual([
      "01",
      "02",
      "03",
      "04",
      "05",
      "06",
      "07",
      "08",
      "09",
      "10",
      "11",
    ])
    const tabs = screen.getByRole("tablist", { name: "Review status" })
    expect(
      within(tabs)
        .getAllByRole("tab")
        .map((tab) => tab.textContent)
    ).toEqual(["To review11", "All11", "Confirmed0", "Rejected0"])
    const first = (await bodyRows())[0]
    expect(first).toHaveTextContent("Energy site A (synthetic)")
    expect(first).toHaveTextContent("85-100")
    expect(first).toHaveTextContent("100%")
    expect(first).toHaveTextContent("12 Sep 11:00")
    expect(first).toHaveTextContent("±15 m")
    expect(first).toHaveTextContent("Radar, Optical, Thermal")
  })

  it("keeps the header sticky and shows the status column only on All", async () => {
    const { router } = renderApp("/list")
    const table = await detectionsTable()
    const headers = within(table).getAllByRole("columnheader")
    for (const header of headers) expect(header).toHaveClass("sticky", "top-0")
    expect(
      within(table).queryByRole("columnheader", { name: "Status" })
    ).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole("tab", { name: /All/ }))
    await waitFor(() => expect(searchOf(router).get("filter")).toBe("all"))
    expect(
      await within(table).findByRole("columnheader", { name: "Status" })
    ).toBeInTheDocument()
    expect((await bodyRows())[0]).toHaveTextContent("To review")
  })

  it("sorts by a header click, toggles the direction and keeps it in the URL", async () => {
    const { router } = renderApp("/list")
    const table = await detectionsTable()
    expect(
      within(table).getByRole("columnheader", { name: "Score" })
    ).toHaveAttribute("aria-sort", "descending")
    await userEvent.click(within(table).getByRole("button", { name: "Rank" }))
    await waitFor(() => expect(searchOf(router).get("sort")).toBe("rank"))
    expect(searchOf(router).get("dir")).toBe("asc")
    expect(
      within(table).getByRole("columnheader", { name: "Rank" })
    ).toHaveAttribute("aria-sort", "ascending")
    await userEvent.click(within(table).getByRole("button", { name: "Rank" }))
    await waitFor(() => expect(searchOf(router).get("dir")).toBe("desc"))
    expect((await rankColumn())[0]).toBe("11")
    await userEvent.click(
      within(table).getByRole("button", { name: "Last observed (UTC)" })
    )
    await waitFor(() =>
      expect(searchOf(router).get("sort")).toBe("last_observed")
    )
    expect((await rankColumn())[0]).toBe("04")
  })

  it("restores tab, sensors and sort from the URL", async () => {
    renderApp("/list?filter=all&sensors=radar&sort=confidence&dir=asc")
    expect(await screen.findByRole("tab", { name: /All/ })).toHaveAttribute(
      "aria-selected",
      "true"
    )
    expect(screen.getByRole("button", { name: "Radar" })).toHaveAttribute(
      "aria-pressed",
      "true"
    )
    const ranks = await rankColumn()
    expect(ranks).toEqual(["08", "03", "02", "04", "01"])
  })

  it("filters by sensor chips with multi-select and recounts the tabs", async () => {
    const { router } = renderApp("/list")
    await bodyRows()
    await userEvent.click(screen.getByRole("button", { name: "Thermal" }))
    await waitFor(() => expect(searchOf(router).get("sensors")).toBe("thermal"))
    expect(await rankColumn()).toEqual([
      "01",
      "02",
      "04",
      "05",
      "06",
      "07",
      "09",
      "11",
    ])
    expect(screen.getByRole("tab", { name: /To review/ })).toHaveTextContent(
      "To review8"
    )
    await userEvent.click(screen.getByRole("button", { name: "Radar" }))
    await waitFor(() =>
      expect(searchOf(router).get("sensors")).toBe("radar,thermal")
    )
    expect(await rankColumn()).not.toContain("10")
    expect(await rankColumn()).toHaveLength(10)
  })

  it("applies the global ?q= search to the rows", async () => {
    renderApp("/list?q=site%20d")
    expect(await rankColumn()).toEqual(["06", "07", "09", "11"])
  })

  it("shows no-results with a clear action that resets every filter", async () => {
    const { router } = renderApp("/list?sensors=ground&q=site%20c")
    expect(
      await screen.findByText("No detections match these filters")
    ).toBeInTheDocument()
    expect(screen.getByRole("tab", { name: /To review/ })).toHaveTextContent(
      "To review0"
    )
    await userEvent.click(screen.getByRole("button", { name: "Clear filters" }))
    await waitFor(() => expect(router.state.location.search).toBe(""))
    expect(await rankColumn()).toHaveLength(11)
  })

  it("says nothing to review when the queue is empty without filters", async () => {
    resetDb({ candidates: [] })
    renderApp("/list")
    expect(await screen.findByText("Nothing to review")).toBeInTheDocument()
    expect(
      screen.queryByRole("button", { name: "Clear filters" })
    ).not.toBeInTheDocument()
  })

  it("shows static skeleton rows only after a second of loading", async () => {
    server.use(
      http.get("*/api/v1/candidates", async () => {
        await delay("infinite")
      })
    )
    renderApp("/list")
    await detectionsTable()
    expect(screen.queryAllByTestId("skeleton-row")).toHaveLength(0)
    await waitFor(
      () => expect(screen.getAllByTestId("skeleton-row")).toHaveLength(8),
      { timeout: 2500 }
    )
    expect(screen.getByRole("tab", { name: "To review" })).toHaveTextContent(
      /^To review$/
    )
  })

  it("selects with a click or Enter and moves with the arrow keys", async () => {
    const { router } = renderApp("/list")
    const rows = await bodyRows()
    expect(rows[0]).toHaveAttribute("aria-current", "true")
    await waitFor(() =>
      expect(
        screen.getByRole("complementary", { name: "Detection detail" })
      ).toBeInTheDocument()
    )

    await userEvent.click(rows[2])
    await waitFor(() =>
      expect(searchOf(router).get("candidate")).toBe(
        rows[2].getAttribute("data-candidate-key")
      )
    )
    await userEvent.keyboard("{ArrowDown}")
    await waitFor(() =>
      expect(searchOf(router).get("candidate")).toBe(
        rows[3].getAttribute("data-candidate-key")
      )
    )
    expect(rows[3]).toHaveFocus()
    await userEvent.keyboard("{ArrowUp}{ArrowUp}")
    await waitFor(() =>
      expect(searchOf(router).get("candidate")).toBe(
        rows[1].getAttribute("data-candidate-key")
      )
    )
    rows[5].focus()
    await userEvent.keyboard("{Enter}")
    await waitFor(() =>
      expect(searchOf(router).get("candidate")).toBe(
        rows[5].getAttribute("data-candidate-key")
      )
    )
    expect(rows[5]).toHaveAttribute("aria-current", "true")
  })

  it("disables «In map view» until the map has stored a viewport", async () => {
    renderApp("/list")
    await bodyRows()
    expect(screen.getByRole("switch", { name: "In map view" })).toBeDisabled()
  })

  it("filters to the stored map viewport when «In map view» is on", async () => {
    sessionStorage.setItem(
      MAP_VIEWPORT_STORAGE_KEY,
      JSON.stringify([30.64, 49.7, 30.74, 49.78])
    )
    const { router } = renderApp("/list")
    await bodyRows()
    const toggle = screen.getByRole("switch", { name: "In map view" })
    expect(toggle).toBeEnabled()
    await userEvent.click(toggle)
    await waitFor(() => expect(searchOf(router).get("inview")).toBe("1"))
    await waitFor(async () => expect(await rankColumn()).toEqual(["01"]))
  })
})
