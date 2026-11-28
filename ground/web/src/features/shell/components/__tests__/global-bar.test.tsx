import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { getOperatorToken } from "@/lib/auth"
import { assignLocation } from "@/lib/navigation"
import { THEME_STORAGE_KEY } from "@/lib/theme-bootstrap"
import { createDevice } from "@/testing/data-generators"
import {
  FakeEventSource,
  installFakeEventSource,
} from "@/testing/mocks/event-source"
import { db, entraViewer, LOGOUT_URL, resetDb } from "@/testing/mocks/handlers"
import {
  act,
  fireEvent,
  renderApp,
  screen,
  waitFor,
  within,
} from "@/testing/test-utils"

vi.mock("maplibre-gl", async () =>
  (await import("@/testing/mocks/maplibre")).createMaplibreMock()
)
vi.mock("@/lib/navigation", () => ({ assignLocation: vi.fn() }))

const NOW = Date.parse("2026-11-28T15:02:41.000Z")

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(NOW)
  installFakeEventSource()
  resetDb()
  localStorage.removeItem(THEME_STORAGE_KEY)
  vi.mocked(assignLocation).mockClear()
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const primaryNav = () => screen.findByRole("navigation", { name: "Primary" })
const dataAge = () => screen.findByRole("list", { name: "Data age" })
const openAccountMenu = async (name = "Olena Kovalenko") =>
  userEvent.click(
    await screen.findByRole("button", { name: `Account: ${name}` })
  )

describe("global-bar navigation (primary-nav)", () => {
  it("marks Map active on / and moves the mark when the operator navigates", async () => {
    const { router } = renderApp("/")
    const nav = within(await primaryNav())
    expect(nav.getByRole("link", { name: "Map" })).toHaveAttribute(
      "aria-current",
      "page"
    )
    expect(nav.getAllByRole("link").map((link) => link.textContent)).toEqual([
      "Map",
      "List",
      "Sensors",
      "Audit log",
    ])
    await userEvent.click(nav.getByRole("link", { name: "Audit log" }))
    await waitFor(() => expect(router.state.location.pathname).toBe("/audit"))
    await waitFor(() =>
      expect(nav.getByRole("link", { name: "Audit log" })).toHaveAttribute(
        "aria-current",
        "page"
      )
    )
    expect(nav.getByRole("link", { name: "Map" })).not.toHaveAttribute(
      "aria-current"
    )
    expect(
      await screen.findByRole("heading", { name: "Audit log" })
    ).toBeInTheDocument()
  })

  it.each([
    ["/list", "Detections list"],
    ["/sensors", "Sensors"],
  ])("renders the shell around %s", async (url, heading) => {
    renderApp(url)
    expect(
      await screen.findByRole("heading", { name: heading })
    ).toBeInTheDocument()
    expect(await primaryNav()).toBeInTheDocument()
  })
})

describe("utc-clock", () => {
  it("shows HH:MM:SS UTC and ticks every second", async () => {
    renderApp("/list")
    const clock = await screen.findByLabelText("Current time UTC")
    expect(clock).toHaveTextContent("15:02:41 UTC")
    vi.setSystemTime(NOW + 1000)
    await waitFor(() => expect(clock).toHaveTextContent("15:02:42 UTC"), {
      timeout: 2000,
    })
  })
})

describe("data-age", () => {
  it("reads feed ages and flags the overdue one", async () => {
    renderApp("/list")
    const list = await dataAge()
    await waitFor(() =>
      expect(within(list).getAllByRole("listitem")).toHaveLength(3)
    )
    const [radar, optical, thermal] = within(list).getAllByRole("listitem")
    expect(radar).toHaveTextContent(/^Radar10 h$/)
    expect(optical).toHaveTextContent(/^Optical12 h$/)
    expect(thermal).toHaveTextContent("Thermal3 d, overdue")
    expect(radar).not.toHaveTextContent("overdue")
  })

  it("adds ground nodes only when a node is not online", async () => {
    resetDb({
      devices: [
        createDevice({ device_id: "fp-edge-01", state: "online" }),
        createDevice({ device_id: "fp-edge-02", state: "offline" }),
        createDevice({ device_id: "fp-edge-03", state: "revoked" }),
      ],
    })
    renderApp("/list")
    expect(
      await within(await dataAge()).findByText("Ground nodes")
    ).toBeInTheDocument()
    expect(within(await dataAge()).getByText("1/2")).toBeInTheDocument()
  })

  it("adds a stale Updates item while the stream is reconnecting", async () => {
    renderApp("/list")
    const list = await dataAge()
    act(() => FakeEventSource.latest().open())
    expect(within(list).queryByText("Updates")).not.toBeInTheDocument()
    vi.setSystemTime(NOW + 5 * 60_000)
    act(() => FakeEventSource.latest().fail())
    const updates = await within(list).findByText("Updates")
    await waitFor(
      () =>
        expect(updates.closest("li")).toHaveTextContent(
          "Updates5 min, overdue"
        ),
      { timeout: 2000 }
    )
    act(() => FakeEventSource.latest().open())
    await waitFor(() =>
      expect(within(list).queryByText("Updates")).not.toBeInTheDocument()
    )
  })
})

describe("global-search", () => {
  it("focuses on / and mirrors the query into ?q=", async () => {
    const { router } = renderApp("/list")
    const search = await screen.findByRole("searchbox", {
      name: "Search by ID, place or MGRS",
    })
    await userEvent.keyboard("/")
    expect(search).toHaveFocus()
    await userEvent.type(search, "#04")
    await waitFor(() => expect(router.state.location.search).toBe("?q=%2304"))
    expect(search).toHaveValue("#04")
  })

  it("focuses on the / key of a Cyrillic layout that types a full stop", async () => {
    renderApp("/list")
    const search = await screen.findByRole("searchbox", {
      name: "Search by ID, place or MGRS",
    })
    fireEvent.keyDown(document.body, { key: ".", code: "Slash" })
    expect(search).toHaveFocus()
    expect(search).toHaveValue("")
  })
})

describe("account-menu", () => {
  it("shows the operator role, starts on the system theme and switches to day, persisted", async () => {
    renderApp("/list")
    await openAccountMenu()
    const menu = await screen.findByRole("menu")
    expect(within(menu).getByText("Operator")).toBeInTheDocument()
    expect(within(menu).getByRole("radio", { name: "System" })).toHaveAttribute(
      "data-state",
      "on"
    )
    await userEvent.click(within(menu).getByRole("radio", { name: "Night" }))
    expect(document.documentElement).toHaveClass("dark")
    await userEvent.click(within(menu).getByRole("radio", { name: "Day" }))
    expect(document.documentElement).toHaveClass("light")
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("light")
    expect(within(menu).getByRole("radio", { name: "Day" })).toHaveAttribute(
      "data-state",
      "on"
    )
  })

  it("calls a reader a viewer", async () => {
    renderApp("/list", { as: "nobody" })
    db.session = entraViewer
    await openAccountMenu(entraViewer.name)
    expect(
      within(await screen.findByRole("menu")).getByText("Viewer")
    ).toBeInTheDocument()
  })

  it("sign out posts the logout with the CSRF header and follows logout_url", async () => {
    renderApp("/list")
    await openAccountMenu()
    await userEvent.click(
      await screen.findByRole("menuitem", { name: "Sign out" })
    )
    await waitFor(() => expect(assignLocation).toHaveBeenCalledWith(LOGOUT_URL))
    const logout = db.requests.find((r) =>
      r.url.endsWith("/api/v1/auth/logout")
    )
    expect(logout?.method).toBe("POST")
    expect(logout?.headers.get("x-requested-with")).toBe("fetch")
  })

  it("sign out drops a static token locally and returns to sign-in", async () => {
    const { router } = renderApp("/list", { as: "token" })
    await openAccountMenu("operator")
    await userEvent.click(
      await screen.findByRole("menuitem", { name: "Sign out" })
    )
    await waitFor(() => expect(router.state.location.pathname).toBe("/sign-in"))
    expect(getOperatorToken()).toBeNull()
    expect(assignLocation).not.toHaveBeenCalled()
    expect(db.requests).toEqual([])
  })

  it("switch account ends the session and returns here after sign-in", async () => {
    const { router } = renderApp("/sensors")
    await openAccountMenu()
    await userEvent.click(
      await screen.findByRole("menuitem", { name: "Switch account" })
    )
    await waitFor(() => expect(router.state.location.pathname).toBe("/sign-in"))
    expect(router.state.location.search).toBe("?return_to=%2Fsensors")
    expect(assignLocation).not.toHaveBeenCalled()
    expect(db.requests.some((r) => r.url.endsWith("/api/v1/auth/logout"))).toBe(
      true
    )
  })
})

const MEASURED_ITEM_WIDTH_PX: Record<string, number> = {
  Radar: 78,
  Optical: 88,
  Thermal: 86,
  "Ground nodes": 124,
  Updates: 107,
}

const measuredBarWidth = (bar: HTMLElement) => {
  const items = within(bar)
    .queryAllByRole("listitem")
    .filter((item) => item.closest("ul[aria-label='Data age']"))
  const monitoring = items.reduce(
    (sum, item) =>
      sum +
      (MEASURED_ITEM_WIDTH_PX[item.querySelector("span")?.textContent ?? ""] ??
        0),
    12 * Math.max(0, items.length - 1)
  )
  const fit = Number(bar.getAttribute("data-fit") ?? 0)
  const wordmark = fit >= 2 ? 0 : 118
  const brandGap = fit >= 2 ? 16 : 40
  const accountName = fit >= 1 ? 0 : 121
  return (
    32 +
    20 +
    wordmark +
    brandGap +
    250 +
    16 +
    200 +
    16 +
    monitoring +
    20 +
    95 +
    20 +
    48 +
    accountName
  )
}

const resizeCallbacks: (() => void)[] = []

class RecordingResizeObserver {
  constructor(callback: () => void) {
    resizeCallbacks.push(callback)
  }
  observe() {}
  unobserve() {}
  disconnect() {}
}

const reportResize = () =>
  act(() => resizeCallbacks.forEach((callback) => callback()))

describe("global-bar fit", () => {
  beforeEach(() => {
    resizeCallbacks.length = 0
    vi.stubGlobal("ResizeObserver", RecordingResizeObserver)
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it("keeps every monitoring item on one line at 1280 px by compacting the brand and account", async () => {
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(
      function (this: HTMLElement) {
        return this.tagName === "HEADER" ? 1280 : 0
      }
    )
    vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockImplementation(
      function (this: HTMLElement) {
        return this.tagName === "HEADER" ? measuredBarWidth(this) : 0
      }
    )
    resetDb({
      devices: [
        createDevice({ device_id: "fp-edge-01", state: "online" }),
        createDevice({ device_id: "fp-edge-02", state: "offline" }),
      ],
    })
    renderApp("/list")
    const list = await dataAge()
    act(() => FakeEventSource.latest().open())
    act(() => FakeEventSource.latest().fail())
    await waitFor(() =>
      expect(within(list).getAllByRole("listitem")).toHaveLength(5)
    )
    for (const item of within(list).getAllByRole("listitem"))
      expect(item).toHaveClass("whitespace-nowrap")
    await screen.findByRole("button", { name: "Account: Olena Kovalenko" })
    reportResize()
    const bar = screen.getByRole("banner")
    await waitFor(() => expect(measuredBarWidth(bar)).toBeLessThanOrEqual(1280))
    expect(bar).toHaveAttribute("data-fit", "2")
    expect(bar).toHaveClass("group/bar")
    const brand = screen.getByRole("link", { name: "EmergencySky" })
    expect(within(brand).getByText("EmergencySky")).toHaveClass(
      "group-data-[fit=2]/bar:hidden"
    )
    const account = screen.getByRole("button", {
      name: "Account: Olena Kovalenko",
    })
    expect(
      within(account).getByText("Olena Kovalenko").parentElement
    ).toHaveClass(
      "group-data-[fit=1]/bar:hidden",
      "group-data-[fit=2]/bar:hidden"
    )
    expect(document.documentElement).not.toHaveClass("overflow-x-hidden")
    expect(document.body).not.toHaveClass("overflow-x-hidden")
  })

  it("drops search, then the clock, then data age so a phone bar never scrolls sideways", async () => {
    const NEEDED_AT_LEVEL = [1400, 1250, 1100, 800, 600, 380]
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(
      function (this: HTMLElement) {
        return this.tagName === "HEADER" ? 390 : 0
      }
    )
    vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockImplementation(
      function (this: HTMLElement) {
        if (this.tagName !== "HEADER") return 0
        return NEEDED_AT_LEVEL[Number(this.getAttribute("data-fit") ?? 0)]
      }
    )
    renderApp("/list")
    await screen.findByRole("button", { name: "Account: Olena Kovalenko" })
    reportResize()
    const bar = screen.getByRole("banner")
    expect(bar).toHaveAttribute("data-fit", "5")
    expect(
      screen
        .getByRole("searchbox")
        .closest(".group-data-\\[fit\\=3\\]\\/bar\\:hidden")
    ).not.toBeNull()
    expect(
      (await dataAge()).closest(".group-data-\\[fit\\=5\\]\\/bar\\:hidden")
    ).not.toBeNull()
  })

  it("keeps the full bar when everything fits", async () => {
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(
      function (this: HTMLElement) {
        return this.tagName === "HEADER" ? 1920 : 0
      }
    )
    vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockImplementation(
      function (this: HTMLElement) {
        return this.tagName === "HEADER" ? measuredBarWidth(this) : 0
      }
    )
    renderApp("/list")
    expect(
      await screen.findByRole("button", { name: "Account: Olena Kovalenko" })
    ).toHaveTextContent("Olena Kovalenko")
    reportResize()
    expect(screen.getByRole("banner")).toHaveAttribute("data-fit", "0")
  })

  it("lets the search shrink to 200 px and shortens its placeholder when narrow", async () => {
    renderApp("/list")
    const search = await screen.findByRole("searchbox", {
      name: "Search by ID, place or MGRS",
    })
    expect(search.closest("search")).toHaveClass(
      "w-[280px]",
      "min-w-[200px]",
      "shrink"
    )
    expect(search).toHaveAttribute("placeholder", "ID, place or MGRS")
  })
})

describe("global-search", () => {
  it("keeps every typed character and mirrors the query in the url", async () => {
    const { router } = renderApp("/list")
    const search = await screen.findByRole("searchbox", {
      name: "Search by ID, place or MGRS",
    })
    await userEvent.type(search, "Site B (synthetic)")
    expect(search).toHaveValue("Site B (synthetic)")
    await waitFor(() =>
      expect(new URLSearchParams(router.state.location.search).get("q")).toBe(
        "Site B (synthetic)"
      )
    )
  })
})
