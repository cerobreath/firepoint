import userEvent from "@testing-library/user-event"
import { http, HttpResponse } from "msw"
import { toast } from "sonner"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { STATION_UNREACHABLE_MESSAGE } from "@/lib/api-client"
import { UNEXPECTED_RESPONSE_MESSAGE } from "@/lib/react-query"
import {
  FakeEventSource,
  installFakeEventSource,
} from "@/testing/mocks/event-source"
import { resetDb } from "@/testing/mocks/handlers"
import { candidateKeyOf } from "@/testing/mocks/kyiv-fixtures"
import { server } from "@/testing/mocks/server"
import { act, renderApp, screen, waitFor, within } from "@/testing/test-utils"

vi.mock("maplibre-gl", async () =>
  (await import("@/testing/mocks/maplibre")).createMaplibreMock()
)

const SITE_A = candidateKeyOf("7110cd64", 1)
const COLD_ROUTE_TIMEOUT = { timeout: 5000 }

type Failure = "server error" | "malformed payload"

const failOnce = (path: string, failure: Failure) =>
  server.use(
    http.get(
      path,
      () =>
        failure === "server error"
          ? HttpResponse.json(
              { detail: "Internal Server Error" },
              { status: 500 }
            )
          : HttpResponse.json({ unexpected: true }),
      { once: true }
    )
  )

const toastError = vi.spyOn(toast, "error")

const unexpectedResponseToasts = () =>
  toastError.mock.calls.filter(
    ([message]) => message === UNEXPECTED_RESPONSE_MESSAGE
  ).length

beforeEach(() => {
  resetDb()
  installFakeEventSource()
  sessionStorage.clear()
  toastError.mockClear()
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe.each<Failure>(["server error", "malformed payload"])(
  "load-error in queue, list, detail, sensors and audit on a %s",
  (failure) => {
    it("the queue says the detections could not be loaded and retries", async () => {
      failOnce("*/api/v1/candidates", failure)
      renderApp(`/?candidate=${SITE_A}`)
      const panel = await screen.findByRole("complementary", {
        name: "Detections",
      })
      const alert = await within(panel).findByRole("alert")
      expect(alert).toHaveTextContent("Detections could not be loaded.")
      expect(within(panel).queryByText("Nothing to review")).toBeNull()
      await userEvent.click(
        within(alert).getByRole("button", { name: "Try again" })
      )
      expect(
        await screen.findByRole("list", { name: "Detection queue" })
      ).toBeInTheDocument()
    })

    it("the list says the detections could not be loaded and retries", async () => {
      failOnce("*/api/v1/candidates", failure)
      renderApp("/list")
      expect(
        await screen.findByText("Detections could not be loaded.")
      ).toBeInTheDocument()
      expect(screen.queryByText("Nothing to review")).toBeNull()
      await userEvent.click(screen.getByRole("button", { name: "Try again" }))
      const table = await screen.findByRole("table", { name: "Detections" })
      await waitFor(() =>
        expect(within(table).getAllByRole("row").length).toBeGreaterThan(1)
      )
    })

    it("the detail pane says the detection could not be loaded and retries", async () => {
      failOnce("*/api/v1/candidates/:key", failure)
      renderApp(`/?candidate=${SITE_A}`)
      const pane = await screen.findByRole("complementary", {
        name: "Detection detail",
      })
      const alert = await within(pane).findByRole(
        "alert",
        {},
        COLD_ROUTE_TIMEOUT
      )
      expect(alert).toHaveTextContent("This detection could not be loaded.")
      await userEvent.click(
        within(alert).getByRole("button", { name: "Try again" })
      )
      await waitFor(() =>
        expect(
          screen.getByRole("complementary", { name: "Detection detail" })
        ).toHaveTextContent("#01")
      )
    })

    it("the sensors sections say their status could not be loaded and retry", async () => {
      failOnce("*/api/v1/feeds", failure)
      failOnce("*/api/v1/devices", failure)
      renderApp("/sensors")
      const feeds = await screen.findByRole(
        "region",
        { name: "Satellite feeds" },
        COLD_ROUTE_TIMEOUT
      )
      const feedsAlert = await within(feeds).findByRole("alert")
      expect(feedsAlert).toHaveTextContent("Feed status could not be loaded.")
      const nodes = screen.getByRole("region", { name: "Ground nodes" })
      const nodesAlert = await within(nodes).findByRole("alert")
      expect(nodesAlert).toHaveTextContent(
        "Ground node status could not be loaded."
      )
      await userEvent.click(
        within(feedsAlert).getByRole("button", { name: "Try again" })
      )
      await userEvent.click(
        within(nodesAlert).getByRole("button", { name: "Try again" })
      )
      await waitFor(() =>
        expect(within(feeds).getAllByRole("row").length).toBeGreaterThan(1)
      )
      expect(
        await within(nodes).findByRole("list", { name: "Ground nodes" })
      ).toBeInTheDocument()
    })

    it("the audit log says it could not be loaded and retries", async () => {
      failOnce("*/api/v1/reviews", failure)
      renderApp("/audit")
      const alert = await screen.findByRole("alert", {}, COLD_ROUTE_TIMEOUT)
      expect(alert).toHaveTextContent("The audit log could not be loaded.")
      await userEvent.click(
        within(alert).getByRole("button", { name: "Try again" })
      )
      const table = await screen.findByRole("table", { name: "Audit log" })
      await waitFor(() =>
        expect(within(table).getAllByRole("row").length).toBeGreaterThan(1)
      )
    })
  }
)

describe("unreadable responses", () => {
  it("are reported once through the error toast", async () => {
    failOnce("*/api/v1/candidates", "malformed payload")
    renderApp(`/?candidate=${SITE_A}`)
    expect(
      await screen.findByText("Detections could not be loaded.")
    ).toBeInTheDocument()
    expect(unexpectedResponseToasts()).toBe(1)
  })

  it("are not reported for a server error, which the api client already toasts", async () => {
    failOnce("*/api/v1/candidates", "server error")
    renderApp(`/?candidate=${SITE_A}`)
    expect(
      await screen.findByText("Detections could not be loaded.")
    ).toBeInTheDocument()
    expect(unexpectedResponseToasts()).toBe(0)
    expect(toastError).toHaveBeenCalledWith("Internal Server Error")
  })
})

describe("an outage after the data has loaded", () => {
  it("keeps the loaded detections on screen and raises one unreachable toast", async () => {
    renderApp("/list")
    const table = await screen.findByRole("table", { name: "Detections" })
    await waitFor(() =>
      expect(within(table).getAllByRole("row").length).toBeGreaterThan(1)
    )
    const loadedRows = within(table).getAllByRole("row").length
    server.use(
      http.get("*/api/v1/*", () => new HttpResponse(null, { status: 503 }))
    )
    act(() => FakeEventSource.latest().open())
    await waitFor(() =>
      expect(toastError).toHaveBeenCalledWith(STATION_UNREACHABLE_MESSAGE, {
        id: "station-unreachable",
      })
    )
    expect(within(table).getAllByRole("row")).toHaveLength(loadedRows)
    expect(screen.queryByText("Detections could not be loaded.")).toBeNull()
    expect(
      toastError.mock.calls.every(
        ([message]) => message === STATION_UNREACHABLE_MESSAGE
      )
    ).toBe(true)
  })
})
