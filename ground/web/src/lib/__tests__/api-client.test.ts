import { http, HttpResponse } from "msw"
import { toast } from "sonner"
import { describe, expect, it, vi } from "vitest"

import { api, STATION_UNREACHABLE_MESSAGE } from "@/lib/api-client"
import { getStationUnreachableSince } from "@/lib/station-reachability"
import { server } from "@/testing/mocks/server"

const captureHeaders = () => {
  const seen: Record<string, Headers> = {}
  server.use(
    http.all("*/api/v1/probe", ({ request }) => {
      seen[request.method] = request.headers
      return HttpResponse.json({})
    })
  )
  return seen
}

describe("api client", () => {
  it("sends cookies with every request", () => {
    expect(api.defaults.withCredentials).toBe(true)
  })

  it.each(["post", "put", "patch", "delete"] as const)(
    "marks unsafe %s requests with X-Requested-With: fetch",
    async (method) => {
      const seen = captureHeaders()
      await api.request({ url: "/api/v1/probe", method })
      expect(seen[method.toUpperCase()].get("x-requested-with")).toBe("fetch")
    }
  )

  it("leaves safe requests unmarked", async () => {
    const seen = captureHeaders()
    await api.get("/api/v1/probe")
    expect(seen.GET.get("x-requested-with")).toBeNull()
  })

  it("shows a toast for a failed request unless it is silent", async () => {
    server.use(
      http.get("*/api/v1/missing", () =>
        HttpResponse.json({ detail: "Not Found" }, { status: 404 })
      )
    )
    const spy = vi.spyOn(toast, "error")
    await expect(api.get("/api/v1/missing", { silent: true })).rejects.toThrow()
    expect(spy).not.toHaveBeenCalled()
    await expect(api.get("/api/v1/missing")).rejects.toThrow()
    expect(spy).toHaveBeenCalledWith("Not Found")
    spy.mockRestore()
  })

  it("turns a burst of gateway errors into one deduplicated unreachable toast", async () => {
    server.use(
      http.get("*/api/v1/outage", () => new HttpResponse(null, { status: 503 }))
    )
    const spy = vi.spyOn(toast, "error")
    await Promise.allSettled([
      api.get("/api/v1/outage"),
      api.get("/api/v1/outage"),
      api.get("/api/v1/outage"),
    ])
    expect(spy).toHaveBeenCalled()
    for (const call of spy.mock.calls)
      expect(call).toEqual([
        STATION_UNREACHABLE_MESSAGE,
        { id: "station-unreachable" },
      ])
    spy.mockRestore()
  })

  it("marks the station unreachable on a gateway error and reachable on the next answer", async () => {
    server.use(
      http.get("*/api/v1/outage", () => new HttpResponse(null, { status: 502 }))
    )
    await expect(api.get("/api/v1/outage")).rejects.toThrow(
      STATION_UNREACHABLE_MESSAGE
    )
    expect(getStationUnreachableSince()).not.toBeNull()
    captureHeaders()
    await api.get("/api/v1/probe")
    expect(getStationUnreachableSince()).toBeNull()
  })
})
