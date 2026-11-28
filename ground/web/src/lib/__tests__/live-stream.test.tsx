import { QueryClientProvider } from "@tanstack/react-query"
import { act, render, screen, waitFor } from "@testing-library/react"
import type { ReactNode } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import {
  FakeEventSource,
  installFakeEventSource,
} from "@/testing/mocks/event-source"
import { createTestQueryClient } from "@/testing/test-utils"
import type { StreamPayloads } from "@/types/stream"

import { candidateKeys } from "../api/candidates/keys"
import { reviewKeys } from "../api/reviews/keys"
import { statsKeys } from "../api/stats/keys"
import { STREAM_REOPEN_DELAY_MS } from "../event-stream"
import {
  LiveStreamProvider,
  useLiveStream,
  useStreamEvent,
} from "../live-stream"
import {
  reportStationReachable,
  reportStationUnreachable,
} from "../station-reachability"

const stream = () => FakeEventSource.instances[0]

beforeEach(() => {
  installFakeEventSource()
})

afterEach(() => {
  vi.unstubAllGlobals()
})

function StatusProbe() {
  const { state, lastEventAt, lostAt } = useLiveStream()
  return (
    <p>
      {state}|{lastEventAt ? "seen" : "none"}|{lostAt ? "lost" : "ok"}
    </p>
  )
}

function setup(children: ReactNode = <StatusProbe />) {
  const client = createTestQueryClient()
  const invalidate = vi.spyOn(client, "invalidateQueries")
  const view = render(
    <QueryClientProvider client={client}>
      <LiveStreamProvider>{children}</LiveStreamProvider>
    </QueryClientProvider>
  )
  return {
    ...view,
    invalidatedKeys: () =>
      invalidate.mock.calls
        .map(([filters]) => filters?.queryKey)
        .filter((key) => key !== undefined),
  }
}

describe("LiveStreamProvider", () => {
  it("opens /api/v1/stream and reports connecting, live and reconnecting", () => {
    setup()
    expect(stream().url).toContain("/api/v1/stream")
    expect(screen.getByText("connecting|none|ok")).toBeInTheDocument()
    act(() => stream().emit("hello", { version: "0.1" }))
    expect(screen.getByText("live|seen|ok")).toBeInTheDocument()
    act(() => stream().fail())
    expect(screen.getByText("reconnecting|seen|lost")).toBeInTheDocument()
    act(() => stream().emit("hello", {}))
    expect(screen.getByText("live|seen|ok")).toBeInTheDocument()
  })

  it("coalesces a burst of events into one invalidation per key", async () => {
    const { invalidatedKeys } = setup()
    const key = "7110cd64-0001-4000-8000-000000000001"
    act(() => {
      for (let i = 0; i < 5; i++)
        stream().emit("candidate.reviewed", {
          candidate_key: key,
          from: "pending_review",
          to: "confirmed",
          actor: "Denys Lysenok",
          revision: 2 + i,
        })
    })
    await waitFor(() =>
      expect(invalidatedKeys()).toEqual([
        candidateKeys.lists(),
        candidateKeys.detail(key),
        statsKeys.all,
        reviewKeys.all,
      ])
    )
  })

  it("publishes typed payloads on the event bus", async () => {
    const created: StreamPayloads["candidate.updated"][] = []
    const ingested: StreamPayloads["evidence.ingested"][] = []
    function Subscriber() {
      useStreamEvent("candidate.updated", (payload) => created.push(payload))
      useStreamEvent("evidence.ingested", (payload) => ingested.push(payload))
      return null
    }
    setup(<Subscriber />)
    act(() => {
      stream().emit("candidate.updated", {
        candidate_key: "k1",
        change: "created",
        rank: 2,
        score: 91,
      })
      stream().emit("candidate.updated", { change: "nonsense" })
      stream().emit("evidence.ingested", {
        evidence_id: "e1",
        sensor: "thermal-ground",
        kind: "thermal_anomaly",
        source: "device:fp-edge-01",
      })
    })
    expect(created).toEqual([
      { candidate_key: "k1", change: "created", rank: 2, score: 91 },
    ])
    expect(ingested[0].sensor).toBe("thermal-ground")
  })

  it("closes the stream on unmount", () => {
    const { unmount } = setup()
    unmount()
    expect(stream().closed).toBe(true)
  })

  it("reopens the stream itself when the browser gives up after an error", () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] })
    try {
      setup()
      act(() => stream().open())
      act(() => stream().fail({ closed: true }))
      expect(screen.getByText("reconnecting|seen|lost")).toBeInTheDocument()
      expect(FakeEventSource.instances).toHaveLength(1)
      act(() => vi.advanceTimersByTime(STREAM_REOPEN_DELAY_MS))
      expect(FakeEventSource.instances).toHaveLength(2)
      act(() => FakeEventSource.latest().open())
      expect(screen.getByText("live|seen|ok")).toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })

  it("leaves a stream the browser is still retrying to the browser", () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] })
    try {
      setup()
      act(() => stream().open())
      act(() => stream().fail())
      act(() => vi.advanceTimersByTime(STREAM_REOPEN_DELAY_MS))
      expect(FakeEventSource.instances).toHaveLength(1)
    } finally {
      vi.useRealTimers()
    }
  })

  it("reports reconnecting while the station is unreachable and reopens a stream that only looked open", () => {
    setup()
    act(() => stream().open())
    act(() => reportStationUnreachable())
    expect(screen.getByText("reconnecting|seen|lost")).toBeInTheDocument()
    act(() => reportStationReachable())
    expect(FakeEventSource.instances).toHaveLength(2)
    expect(stream().closed).toBe(true)
    act(() => FakeEventSource.latest().open())
    expect(screen.getByText("live|seen|ok")).toBeInTheDocument()
  })

  it("keeps the stream that brought the station back", () => {
    setup()
    act(() => reportStationUnreachable())
    act(() => stream().open())
    expect(FakeEventSource.instances).toHaveLength(1)
    expect(screen.getByText("live|seen|ok")).toBeInTheDocument()
  })

  it("opens a fresh stream when the station answers again and the stream is not live", () => {
    setup()
    act(() => reportStationUnreachable())
    act(() => stream().fail())
    act(() => reportStationReachable())
    expect(FakeEventSource.instances).toHaveLength(2)
    expect(FakeEventSource.instances[0].closed).toBe(true)
  })
})
