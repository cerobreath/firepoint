import userEvent from "@testing-library/user-event"
import { http, HttpResponse } from "msw"
import { toast } from "sonner"
import {
  afterEach,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest"

import { TOAST_DURATION_MS } from "@/features/notifications/hooks/use-thermal-toasts"
import { resetNotificationCenter } from "@/features/notifications/stores/notification-center"
import { beginDecision } from "@/lib/decision-activity"
import {
  FakeEventSource,
  installFakeEventSource,
} from "@/testing/mocks/event-source"
import { db, resetDb } from "@/testing/mocks/handlers"
import { server } from "@/testing/mocks/server"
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

const NOW = Date.parse("2026-11-28T15:01:20.000Z")
const MINUTE_MS = 60_000

beforeAll(() => {
  Element.prototype.setPointerCapture ??= vi.fn()
  Element.prototype.releasePointerCapture ??= vi.fn()
  Element.prototype.hasPointerCapture ??= vi.fn(() => false)
})

beforeEach(() => {
  resetNotificationCenter()
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(NOW)
  installFakeEventSource()
  resetDb()
})

afterEach(() => {
  toast.dismiss()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const keyOfRank = (rank: number) => {
  const candidate = db.candidates.find(
    (c) => c.properties.active && c.properties.rank === rank
  )
  if (!candidate) throw new Error(`no candidate ranked ${rank}`)
  return candidate.id
}

const stream = () => FakeEventSource.latest()

async function openApp(url = "/list") {
  const view = renderApp(url)
  await screen.findByRole("navigation", { name: "Primary" }, { timeout: 5000 })
  await waitFor(() => expect(stream()).toBeDefined())
  act(() => stream().open())
  return view
}

const created = (candidateKey: string, rank: number) =>
  act(() =>
    stream().emit("candidate.updated", {
      candidate_key: candidateKey,
      change: "created",
      rank,
      score: 90,
    })
  )

const thermal = (evidenceId: string, device = "fp-edge-01") =>
  act(() =>
    stream().emit("evidence.ingested", {
      evidence_id: evidenceId,
      sensor: "thermal-ground",
      kind: "hotspot",
      source: `device:${device}`,
    })
  )

const detectionBanner = () =>
  screen.queryByRole("region", { name: "New high-priority detection" })

describe("notification-banners: detection-banner in banner-frame", () => {
  it("announces a detection ranked in the top three with place and sensors", async () => {
    await openApp()
    created(keyOfRank(2), 2)
    const banner = await screen.findByRole("region", {
      name: "New high-priority detection",
    })
    await waitFor(() =>
      expect(banner).toHaveTextContent(
        "New detection ranked#2:Energy site B (synthetic)·Sentinel-1 and Sentinel-3"
      )
    )
  })

  it("uses coordinates when the detection has no named site", async () => {
    await openApp()
    created(keyOfRank(4), 3)
    const banner = await screen.findByRole("region", {
      name: "New high-priority detection",
    })
    await waitFor(() => expect(banner).toHaveTextContent("#3:50.1349, 31.8726"))
  })

  it("does not raise a banner for a detection ranked below the top three", async () => {
    await openApp()
    created(keyOfRank(5), 5)
    created(keyOfRank(4), 4)
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 50))
    })
    expect(detectionBanner()).not.toBeInTheDocument()
  })

  it("keeps one banner on the best-ranked detection and counts the rest", async () => {
    await openApp()
    created(keyOfRank(2), 2)
    created(keyOfRank(1), 1)
    created(keyOfRank(3), 3)
    const banner = await screen.findByRole("region", {
      name: "New high-priority detection",
    })
    await waitFor(() =>
      expect(banner).toHaveTextContent(/New detection ranked#1.*\+2 more/)
    )
    expect(
      screen.getAllByRole("region", { name: "New high-priority detection" })
    ).toHaveLength(1)
  })

  it("shows the best-ranked detection on the map and clears the banner", async () => {
    const { router } = await openApp()
    created(keyOfRank(2), 2)
    created(keyOfRank(1), 1)
    await userEvent.click(await screen.findByRole("button", { name: "Show" }))
    await waitFor(() =>
      expect(
        router.state.location.pathname + router.state.location.search
      ).toBe(`/?candidate=${keyOfRank(1)}`)
    )
    await waitFor(() => expect(detectionBanner()).not.toBeInTheDocument())
  })

  it("rate-limits to one banner per ten minutes and remembers dismissed detections", async () => {
    await openApp()
    created(keyOfRank(2), 2)
    await userEvent.click(
      await screen.findByRole("button", { name: "Dismiss" })
    )
    await waitFor(() => expect(detectionBanner()).not.toBeInTheDocument())

    created(keyOfRank(1), 1)
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 50))
    })
    expect(detectionBanner()).not.toBeInTheDocument()

    vi.setSystemTime(NOW + 11 * MINUTE_MS)
    created(keyOfRank(2), 2)
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 50))
    })
    expect(detectionBanner()).not.toBeInTheDocument()

    created(keyOfRank(3), 3)
    expect(
      await screen.findByRole("region", {
        name: "New high-priority detection",
      })
    ).toHaveTextContent("#3")
  })
})

describe("notification-banners: connection lost", () => {
  beforeEach(() => {
    vi.useFakeTimers({
      shouldAdvanceTime: true,
      toFake: ["setTimeout", "clearTimeout", "Date"],
    })
    vi.setSystemTime(NOW)
  })

  const connectionBanner = () =>
    screen.queryByRole("region", { name: "Connection lost" })

  it("appears after five seconds without the stream and goes away when it is back", async () => {
    await openApp()
    act(() => stream().fail())
    act(() => vi.advanceTimersByTime(4900))
    expect(connectionBanner()).not.toBeInTheDocument()

    act(() => vi.advanceTimersByTime(200))
    expect(
      await screen.findByRole("region", { name: "Connection lost" })
    ).toHaveTextContent("Connection to the ground station lost. Reconnecting…")

    act(() => stream().open())
    await waitFor(() => expect(connectionBanner()).not.toBeInTheDocument())
  })

  it("appears when the stream never opens within five seconds of page load", async () => {
    renderApp("/list")
    await screen.findByRole(
      "navigation",
      { name: "Primary" },
      { timeout: 5000 }
    )
    act(() => vi.advanceTimersByTime(5100))
    expect(
      await screen.findByRole(
        "region",
        { name: "Connection lost" },
        { timeout: 3000 }
      )
    ).toBeInTheDocument()
    act(() => stream().open())
    await waitFor(() => expect(connectionBanner()).not.toBeInTheDocument(), {
      timeout: 3000,
    })
  })

  it("appears when the station stops answering while the stream still looks open", async () => {
    await openApp()
    const dataAge = screen.getByRole("list", { name: "Data age" })
    await within(dataAge).findByText("Radar", {}, { timeout: 3000 })
    server.use(
      http.get("*/api/v1/*", () => new HttpResponse(null, { status: 503 }))
    )
    act(() => stream().open())
    expect(
      await within(dataAge).findByText("Updates", {}, { timeout: 3000 })
    ).toBeInTheDocument()
    act(() => vi.advanceTimersByTime(5100))
    expect(
      await screen.findByRole(
        "region",
        { name: "Connection lost" },
        { timeout: 3000 }
      )
    ).toBeInTheDocument()
    server.resetHandlers()
    act(() => stream().open())
    await waitFor(() => expect(connectionBanner()).not.toBeInTheDocument(), {
      timeout: 3000,
    })
    expect(within(dataAge).queryByText("Updates")).toBeNull()
  })

  it("stays hidden when the stream recovers within five seconds", async () => {
    await openApp()
    act(() => stream().fail())
    act(() => vi.advanceTimersByTime(3000))
    act(() => stream().open())
    act(() => vi.advanceTimersByTime(5000))
    expect(connectionBanner()).not.toBeInTheDocument()
  })
})

describe("notification-toaster: thermal-toast", () => {
  const toasts = () => screen.queryAllByText("Thermal anomaly")

  it("pops a toast with the node and UTC time for thermal ground evidence only", async () => {
    await openApp()
    act(() =>
      stream().emit("evidence.ingested", {
        evidence_id: "s2-evidence",
        sensor: "sentinel-2",
        source: "screen:kyiv",
      })
    )
    thermal("thermal-1")
    expect(await screen.findByText("Thermal anomaly")).toBeInTheDocument()
    expect(
      screen.getByText("fp-edge-01 · 1 hit · 15:01 UTC")
    ).toBeInTheDocument()
    expect(toasts()).toHaveLength(1)
  })

  it("folds repeated hits from one node into one toast with a count", async () => {
    await openApp()
    for (const id of ["t1", "t2", "t3"]) thermal(id)
    await waitFor(() => expect(toasts()).toHaveLength(1))
    expect(
      await screen.findByText("fp-edge-01 · 3 hits · 15:01 UTC")
    ).toBeInTheDocument()
  })

  it("keeps at most four toasts on screen", async () => {
    await openApp()
    for (const [index, id] of ["t1", "t2", "t3", "t4", "t5", "t6"].entries())
      thermal(id, `fp-edge-0${index + 1}`)
    await waitFor(() => expect(toasts().length).toBeGreaterThan(0))
    await waitFor(() => expect(toasts()).toHaveLength(4))
  })

  it("closes each toast after ten seconds even while the pointer rests on the stack", async () => {
    vi.useFakeTimers({
      toFake: ["Date", "setTimeout", "clearTimeout"],
      shouldAdvanceTime: true,
    })
    vi.setSystemTime(NOW)
    await openApp()
    thermal("t1")
    await waitFor(() => expect(toasts()).toHaveLength(1))
    const stack = document.querySelector("[data-sonner-toaster]")
    expect(stack).not.toBeNull()
    if (stack) {
      fireEvent.mouseEnter(stack)
      fireEvent.mouseMove(stack)
    }
    act(() => vi.advanceTimersByTime(TOAST_DURATION_MS + 1000))
    await waitFor(() => expect(toasts()).toHaveLength(0))
  })

  it("holds toasts while the operator is deciding and releases them afterwards", async () => {
    await openApp()
    let endDecision = () => {}
    act(() => {
      endDecision = beginDecision()
    })
    thermal("t1")
    thermal("t2")
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 50))
    })
    expect(toasts()).toHaveLength(0)

    act(() => endDecision())
    await waitFor(() => expect(toasts()).toHaveLength(1))
    expect(
      screen.getByText("fp-edge-01 · 2 hits · 15:01 UTC")
    ).toBeInTheDocument()
  })

  it("also respects a decision marked in the page with data-decision-active", async () => {
    await openApp()
    const form = document.createElement("div")
    form.setAttribute("data-decision-active", "true")
    document.body.append(form)
    thermal("t1")
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 50))
    })
    expect(toasts()).toHaveLength(0)

    act(() => form.remove())
    await waitFor(() => expect(toasts()).toHaveLength(1))
  })

  it("opens the detection that holds the evidence from Show", async () => {
    const [candidate] = db.candidates
    const evidenceId = candidate.properties.evidence[0].evidence_id
    const { router } = await openApp("/")
    await waitFor(() => expect(router.state.location.pathname).toBe("/"))
    await screen.findAllByText(/Energy site A \(synthetic\)/)
    await userEvent.click(await screen.findByRole("link", { name: "List" }))
    await waitFor(() => expect(router.state.location.pathname).toBe("/list"))
    thermal(evidenceId)
    await userEvent.click(await screen.findByRole("button", { name: "Show" }))
    await waitFor(() =>
      expect(router.state.location.search).toBe(`?candidate=${candidate.id}`)
    )
  })
})

describe("notification-center: history and unread count", () => {
  const bell = () => screen.findByRole("button", { name: /^Notifications/ })

  it("counts unread detections, thermal groups and connection changes on the bell", async () => {
    await openApp()
    created(keyOfRank(2), 2)
    thermal("t1")
    thermal("t2")
    expect(
      await screen.findByRole("button", { name: "Notifications, 2 unread" })
    ).toBeInTheDocument()
  })

  it("lists the history newest first and marks it read when closed", async () => {
    await openApp()
    created(keyOfRank(2), 2)
    thermal("t1")
    thermal("t2")
    await userEvent.click(await bell())
    const history = await screen.findByRole("list", {
      name: "Notification history",
    })
    const [first, second] = within(history).getAllByRole("listitem")
    expect(first).toHaveTextContent("Thermal anomaly · fp-edge-01")
    expect(first).toHaveTextContent("2 hits")
    expect(second).toHaveTextContent("New detection #2")
    expect(within(history).getAllByLabelText("Unread")).toHaveLength(2)
    await userEvent.keyboard("{Escape}")
    expect(
      await screen.findByRole("button", { name: "Notifications" })
    ).toBeInTheDocument()
  })

  it("opens the detection from the history", async () => {
    const { router } = await openApp()
    created(keyOfRank(2), 2)
    await userEvent.click(await bell())
    const history = await screen.findByRole("list", {
      name: "Notification history",
    })
    await userEvent.click(within(history).getByRole("button"))
    await waitFor(() =>
      expect(router.state.location.search).toBe(`?candidate=${keyOfRank(2)}`)
    )
  })

  it("clears the history", async () => {
    await openApp()
    thermal("t1")
    await userEvent.click(await bell())
    await userEvent.click(await screen.findByRole("button", { name: "Clear" }))
    expect(
      await screen.findByText("Nothing in the last 24 hours.")
    ).toBeInTheDocument()
  })
})
