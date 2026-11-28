import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import {
  createCandidate,
  createDevice,
  createThermalEvidence,
} from "@/testing/data-generators"
import { installFakeEventSource } from "@/testing/mocks/event-source"
import { db, entraViewer, resetDb } from "@/testing/mocks/handlers"
import { kyivDevices } from "@/testing/mocks/kyiv-fixtures"
import {
  fireEvent,
  renderApp,
  screen,
  waitFor,
  within,
} from "@/testing/test-utils"
import type { StreamStatus } from "@/types/api"

import {
  CONNECT_GRACE_MS,
  playerState,
  snapshotFilename,
} from "../../utils/live-view"

vi.mock("maplibre-gl", async () =>
  (await import("@/testing/mocks/maplibre")).createMaplibreMock()
)

const NOW = Date.parse("2026-11-28T19:22:06.000Z")
const CAMERA_URL = "/sensors/fp-edge-01/live"
const PREVIEW_URL = "http://192.168.1.40:8080/preview.mjpg"
const COLD_ROUTE = { timeout: 5000 }
const NEXT_TICK = { timeout: 3000 }

const isoAt = (offsetMs: number) => new Date(NOW + offsetMs).toISOString()

const liveStream = (over: Partial<StreamStatus> = {}): StreamStatus => ({
  watchers: 1,
  requested_fps: 4,
  last_frame_at: isoAt(-400),
  last_frame_seq: 812,
  frames_per_s_recent: 4,
  ...over,
})

const seedNode = ({
  stream,
  state = "online",
  previewUrl,
}: {
  stream?: StreamStatus
  state?: "online" | "offline"
  previewUrl?: string
} = {}) => {
  const [node] = kyivDevices(NOW)
  const device = {
    ...node,
    state,
    status: node.status && { ...node.status, preview_url: previewUrl },
  }
  resetDb({
    devices: [device],
    streams: stream ? { "fp-edge-01": stream } : {},
  })
}

const player = () =>
  screen.findByRole("region", { name: "Live view, fp-edge-01" }, COLD_ROUTE)

const streamImage = () =>
  screen.queryByRole("img", { name: "Live view from fp-edge-01" })

const advanceClock = (ms: number) => vi.setSystemTime(Date.now() + ms)

class ReachablePreview {
  onload: (() => void) | null = null
  onerror: (() => void) | null = null
  removeAttribute() {}
  set src(url: string) {
    if (url) queueMicrotask(() => this.onload?.())
  }
}

class UnreachablePreview extends ReachablePreview {
  set src(url: string) {
    if (url) queueMicrotask(() => this.onerror?.())
  }
}

const captureDownloads = () => {
  const downloads: string[] = []
  Object.assign(URL, {
    createObjectURL: vi.fn(() => "blob:frame"),
    revokeObjectURL: vi.fn(),
  })
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement
  ) {
    downloads.push(this.download)
  })
  return downloads
}

const allowFullscreen = () => {
  Object.defineProperty(document, "fullscreenEnabled", {
    configurable: true,
    value: true,
  })
  const requestFullscreen = vi.fn(() => Promise.resolve())
  HTMLElement.prototype.requestFullscreen = requestFullscreen
  return requestFullscreen
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] })
  vi.setSystemTime(NOW)
  installFakeEventSource()
  seedNode({ stream: liveStream() })
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  Reflect.deleteProperty(URL, "createObjectURL")
  Reflect.deleteProperty(URL, "revokeObjectURL")
  Reflect.deleteProperty(document, "fullscreenEnabled")
  Reflect.deleteProperty(HTMLElement.prototype, "requestFullscreen")
})

describe("live-player: player states", () => {
  it("shows the relayed stream as live with latency and fps from stream-status", async () => {
    renderApp(CAMERA_URL)
    const view = await player()
    expect(await within(view).findByText("Live")).toBeInTheDocument()
    expect(
      within(view).getByText("400 ms · 4.0 fps · Via ground station")
    ).toBeInTheDocument()
    expect(streamImage()?.getAttribute("src")).toMatch(
      /\/api\/v1\/devices\/fp-edge-01\/live\.mjpg$/
    )
  })

  it("follows each stream-status poll", async () => {
    renderApp(CAMERA_URL)
    const view = await player()
    await within(view).findByText(/400 ms · 4\.0 fps/)
    db.streams["fp-edge-01"] = liveStream({
      last_frame_at: isoAt(1700),
      last_frame_seq: 819,
      frames_per_s_recent: 3.5,
    })
    advanceClock(2000)
    expect(
      await within(view).findByText(/300 ms · 3\.5 fps/, {}, NEXT_TICK)
    ).toBeInTheDocument()
  })

  it("marks the stream stalled after 3 s without a frame and dims the last one", async () => {
    renderApp(CAMERA_URL)
    const view = await player()
    await within(view).findByText("Live")
    advanceClock(4600)
    expect(
      await within(view).findByText("Stalled 5 s", {}, NEXT_TICK)
    ).toBeInTheDocument()
    expect(
      within(view).getByText("No new frame from the node")
    ).toBeInTheDocument()
    expect(streamImage()).toHaveClass("opacity-40")
  })

  it("says connecting while the node has not started sending", async () => {
    seedNode({
      stream: liveStream({ last_frame_at: null, last_frame_seq: null }),
    })
    renderApp(CAMERA_URL)
    const view = await player()
    expect(await within(view).findByText("Connecting…")).toBeInTheDocument()
  })

  it("says no frames yet once the grace period has passed", async () => {
    seedNode({
      stream: liveStream({ last_frame_at: null, last_frame_seq: null }),
    })
    renderApp(CAMERA_URL)
    const view = await player()
    await within(view).findByText("Connecting…")
    advanceClock(CONNECT_GRACE_MS + 1000)
    expect(
      await within(view).findByText("No frames yet", {}, NEXT_TICK)
    ).toBeInTheDocument()
    expect(
      within(view).getByText("The node starts sending on its next heartbeat")
    ).toBeInTheDocument()
  })

  it("shows the last still with its age when the node is offline, without opening the stream", async () => {
    seedNode({
      state: "offline",
      stream: liveStream({ last_frame_at: isoAt(-14 * 60_000) }),
    })
    renderApp(CAMERA_URL)
    const view = await player()
    expect(await within(view).findByText("Node offline")).toBeInTheDocument()
    expect(
      await within(view).findByText("Last frame 14 min ago")
    ).toBeInTheDocument()
    expect(
      within(view).getByRole("img", { name: "Last frame from fp-edge-01" })
    ).toHaveAttribute(
      "src",
      expect.stringMatching(/\/devices\/fp-edge-01\/frame\?seq=812$/)
    )
    expect(streamImage()).not.toBeInTheDocument()
    expect(
      within(view).getByRole("button", { name: "Pause live view" })
    ).toBeDisabled()
  })

  it("decides states from the inputs alone", () => {
    const base = {
      deviceState: "online" as const,
      paused: false,
      source: "relay" as const,
      status: liveStream(),
      statusFailed: false,
      directShowing: false,
      nodeFps: 8.7,
      openedAt: NOW,
      now: NOW,
    }
    expect(playerState({ ...base, status: undefined }).kind).toBe("connecting")
    expect(
      playerState({ ...base, status: undefined, statusFailed: true }).kind
    ).toBe("unavailable")
    expect(playerState({ ...base, paused: true }).kind).toBe("paused")
    expect(playerState({ ...base, source: "probing" }).kind).toBe("connecting")
    expect(
      playerState({
        ...base,
        status: liveStream({ last_frame_at: isoAt(-60_000) }),
      }).kind
    ).toBe("connecting")
    expect(
      playerState({ ...base, source: "direct", directShowing: true })
    ).toEqual({ kind: "live", latencyMs: null, fps: 8.7 })
  })
})

describe("live-player: controls", () => {
  it("pause removes the stream image so the watcher unregisters, resume reopens it", async () => {
    renderApp(CAMERA_URL)
    const view = await player()
    await within(view).findByText("Live")
    const before = streamImage()?.getAttribute("src")
    await userEvent.click(
      within(view).getByRole("button", { name: "Pause live view" })
    )
    expect(streamImage()).not.toBeInTheDocument()
    expect(within(view).getByText("Paused")).toBeInTheDocument()
    expect(
      within(view).getByRole("img", { name: "Last frame from fp-edge-01" })
    ).toBeInTheDocument()
    await userEvent.click(
      within(view).getByRole("button", { name: "Resume live view" })
    )
    const reopened = streamImage()?.getAttribute("src")
    expect(reopened).toMatch(/live\.mjpg\?attempt=1$/)
    expect(reopened).not.toBe(before)
  })

  it("downloads the current frame named after the node and its capture time", async () => {
    seedNode({
      stream: liveStream({ last_frame_at: "2026-11-28T19:22:05.412Z" }),
    })
    const downloads = captureDownloads()
    renderApp(CAMERA_URL)
    const view = await player()
    await within(view).findByText("Live")
    await userEvent.click(
      within(view).getByRole("button", { name: "Save snapshot" })
    )
    await waitFor(() =>
      expect(downloads).toEqual(["fp-edge-01_2026-11-28T19-22-05Z.jpg"])
    )
    expect(URL.createObjectURL).toHaveBeenCalledWith(expect.any(Blob))
    expect(
      await screen.findByText("Saved fp-edge-01_2026-11-28T19-22-05Z.jpg")
    ).toBeInTheDocument()
  })

  it("names snapshots with UTC seconds and no colons", () => {
    expect(snapshotFilename("fp-edge-01", "2026-11-28T21:22:05+02:00")).toBe(
      "fp-edge-01_2026-11-28T19-22-05Z.jpg"
    )
  })

  it("answers F, Space and S by key position, also on a Cyrillic layout", async () => {
    const requestFullscreen = allowFullscreen()
    const downloads = captureDownloads()
    renderApp(CAMERA_URL)
    const view = await player()
    await within(view).findByText("Live")

    fireEvent.keyDown(window, { key: "а", code: "KeyF" })
    expect(requestFullscreen).toHaveBeenCalledTimes(1)

    fireEvent.keyDown(window, { key: "і", code: "KeyS" })
    await waitFor(() => expect(downloads).toHaveLength(1))

    fireEvent.keyDown(window, { key: " ", code: "Space" })
    expect(
      await within(view).findByRole("button", { name: "Resume live view" })
    ).toBeInTheDocument()
    expect(streamImage()).not.toBeInTheDocument()
  })
})

describe("live-player: direct or relayed", () => {
  it("plays the node's own preview when the local network reaches it", async () => {
    vi.stubGlobal("Image", ReachablePreview)
    seedNode({ stream: liveStream(), previewUrl: PREVIEW_URL })
    renderApp(CAMERA_URL)
    const view = await player()
    const image = await within(view).findByRole("img", {
      name: "Live view from fp-edge-01",
    })
    expect(image).toHaveAttribute("src", PREVIEW_URL)
    fireEvent.load(image)
    expect(await within(view).findByText("Live")).toBeInTheDocument()
    expect(
      within(view).getByText("Latency not measured · 8.7 fps · Direct")
    ).toBeInTheDocument()
  })

  it("falls back to the ground relay when the preview probe fails", async () => {
    vi.stubGlobal("Image", UnreachablePreview)
    seedNode({ stream: liveStream(), previewUrl: PREVIEW_URL })
    renderApp(CAMERA_URL)
    const view = await player()
    expect(
      await within(view).findByText(/Via ground station$/)
    ).toBeInTheDocument()
    expect(streamImage()?.getAttribute("src")).toMatch(/live\.mjpg$/)
  })

  it("switches to the relay when the direct stream breaks", async () => {
    vi.stubGlobal("Image", ReachablePreview)
    seedNode({ stream: liveStream(), previewUrl: PREVIEW_URL })
    renderApp(CAMERA_URL)
    const view = await player()
    const image = await within(view).findByRole("img", {
      name: "Live view from fp-edge-01",
    })
    fireEvent.error(image)
    await waitFor(() =>
      expect(streamImage()?.getAttribute("src")).toMatch(/live\.mjpg$/)
    )
  })
})

describe("camera-page: live-telemetry, recent-detections, activity-timeline", () => {
  it("draws the last 30 minutes with the node's flags on their own lane", async () => {
    resetDb({
      devices: db.devices,
      streams: db.streams,
      candidates: [
        createCandidate({
          candidate_key: "c-recent",
          evidence: [
            createThermalEvidence({
              evidence_id: "ev-recent",
              observed_at: isoAt(-5 * 60_000),
            }),
          ],
        }),
      ],
    })
    renderApp(CAMERA_URL)
    const timeline = await screen.findByRole(
      "region",
      { name: "Last 30 min" },
      COLD_ROUTE
    )
    for (const lane of ["Link", "Frame rate", "Flagged", "Camera moved"])
      expect(within(timeline).getByText(lane)).toBeInTheDocument()
    const flagged = within(timeline).getByText("Flagged").nextElementSibling
    await waitFor(() =>
      expect(flagged?.querySelectorAll("svg")).toHaveLength(1)
    )
    expect(within(timeline).getByText("now")).toBeInTheDocument()
  })

  it("lists the node's telemetry next to the player", async () => {
    renderApp(CAMERA_URL)
    const telemetry = await screen.findByRole(
      "complementary",
      { name: "Telemetry for fp-edge-01" },
      COLD_ROUTE
    )
    for (const [label, value] of [
      ["Frame rate", "8.7 fps"],
      ["Latency p95", "212 ms"],
      ["Tracks", "1"],
      ["Link", "Up"],
      ["Sync", "Online"],
      ["Queue", "0"],
      ["Repeats", "41"],
      ["Residual heat", "6"],
    ])
      expect(within(telemetry).getByText(label).nextSibling).toHaveTextContent(
        value
      )
    expect(
      screen.getByRole("heading", { level: 1, name: "Bench rig, Chernihiv" })
    ).toBeInTheDocument()
    expect(
      within(await player()).getByText("51.4982, 31.2893 ±25 m")
    ).toBeInTheDocument()
  })

  it("tells a viewer that diagnostics are for operators", async () => {
    renderApp(CAMERA_URL, { as: "nobody" })
    db.session = entraViewer
    const telemetry = await screen.findByRole(
      "complementary",
      { name: "Telemetry for fp-edge-01" },
      COLD_ROUTE
    )
    expect(
      await within(telemetry).findByText(
        "Diagnostics are available to operators."
      )
    ).toBeInTheDocument()
    expect(within(telemetry).queryByText("Frame rate")).not.toBeInTheDocument()
  })

  it("marks a node with queued events and a down link in amber", async () => {
    const [node] = kyivDevices(NOW)
    resetDb({
      devices: [
        {
          ...node,
          status: node.status && {
            ...node.status,
            link: "down",
            queue_pending: 23,
          },
        },
      ],
      streams: db.streams,
    })
    renderApp(CAMERA_URL)
    const telemetry = await screen.findByRole(
      "complementary",
      { name: "Telemetry for fp-edge-01" },
      COLD_ROUTE
    )
    expect(within(telemetry).getByText("Queue").nextSibling).toHaveTextContent(
      "23"
    )
    expect(within(telemetry).getByText("23")).toHaveClass("text-stale-label")
    expect(within(telemetry).getByText("Down")).toHaveClass("text-stale-label")
  })

  it("shows this node's thermal detections, opens crops in the lightbox and links to the map", async () => {
    const candidate = createCandidate({
      candidate_key: "c-thermal",
      rank: 3,
      evidence: [
        createThermalEvidence({ evidence_id: "ev-1" }),
        createThermalEvidence({
          evidence_id: "ev-other-node",
          device_id: "fp-edge-02",
        }),
      ],
    })
    resetDb({
      devices: db.devices,
      streams: db.streams,
      candidates: [candidate],
    })
    const { router } = renderApp(CAMERA_URL)
    const strip = await screen.findByRole(
      "list",
      { name: "Recent detections from fp-edge-01" },
      COLD_ROUTE
    )
    expect(within(strip).getAllByRole("listitem")).toHaveLength(1)
    await userEvent.click(
      within(strip).getByRole("button", {
        name: "Open Thermal crop, fp-edge-01 14:52:10 UTC",
      })
    )
    expect(
      await screen.findByText("Thermal ground · fp-edge-01 · 28 Nov 14:52 UTC")
    ).toBeInTheDocument()
    await userEvent.keyboard("{Escape}")
    await waitFor(() =>
      expect(
        screen.queryByText("Thermal ground · fp-edge-01 · 28 Nov 14:52 UTC")
      ).not.toBeInTheDocument()
    )
    await userEvent.click(
      within(strip).getByRole("link", {
        name: "Show detection #03 on the map, Hotspot · Static, 14:52:10 UTC",
      })
    )
    await waitFor(() =>
      expect(router.state.location.search).toBe("?candidate=c-thermal")
    )
  })

  it("says so when the node is unknown", async () => {
    renderApp("/sensors/fp-edge-99/live")
    expect(
      await screen.findByRole(
        "heading",
        { name: "No ground node fp-edge-99" },
        COLD_ROUTE
      )
    ).toBeInTheDocument()
  })
})

describe("node-tiles: opening the camera view", () => {
  it("opens the camera view from the node tile", async () => {
    const { router } = renderApp("/sensors")
    await userEvent.click(
      await screen.findByRole(
        "link",
        { name: "Live view, Bench rig, Chernihiv" },
        COLD_ROUTE
      )
    )
    await waitFor(() => expect(router.state.location.pathname).toBe(CAMERA_URL))
  })

  it("offers no live view for a revoked node", async () => {
    resetDb({ devices: [createDevice({ state: "revoked" })] })
    renderApp("/sensors")
    await screen.findByRole("listitem", { name: "Pi 5 bench rig" }, COLD_ROUTE)
    expect(
      screen.queryByRole("link", { name: /^Live view/ })
    ).not.toBeInTheDocument()
  })
})
