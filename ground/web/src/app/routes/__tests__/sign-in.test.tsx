import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { getOperatorToken } from "@/lib/auth"
import { assignLocation } from "@/lib/navigation"
import { db, LOGOUT_URL, resetDb } from "@/testing/mocks/handlers"
import { renderApp, screen, waitFor, within } from "@/testing/test-utils"

vi.mock("maplibre-gl", async () =>
  (await import("@/testing/mocks/maplibre")).createMaplibreMock()
)
vi.mock("@/lib/navigation", () => ({ assignLocation: vi.fn() }))

beforeEach(() => {
  resetDb()
  vi.mocked(assignLocation).mockClear()
})

const microsoftLink = () =>
  screen.findByRole("link", { name: "Sign in with Microsoft" })

describe("sign-in route (require-auth, sign-in-actions, microsoft-sign-in-button, access-token-form, sign-in-hero)", () => {
  it("renders the design copy", async () => {
    renderApp("/sign-in", { as: "nobody" })
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "Satellite detections, ranked for review",
      })
    ).toBeInTheDocument()
    for (const text of [
      "EmergencySky",
      "Sentinel-1, 2, 3 and thermal ground sensors in one queue. An operator confirms every result.",
      "Use your work or school account.",
      "CASSINI Hackathon 2026 · Fire Point challenge",
      "Kyiv region · illustrative",
      "Sentinel-2 cloudless 2023 by EOX (contains modified Copernicus Sentinel data 2023)",
    ])
      expect(screen.getByText(text)).toBeInTheDocument()
    expect(
      screen.getByText(/Authorized use only\. Activity is logged\./)
    ).toBeInTheDocument()
    expect(
      screen.getByRole("img", { name: /Sentinel-2 cloudless mosaic/ })
    ).toBeInTheDocument()
  })

  it("microsoft-sign-in-button is a full-page link to the login endpoint", async () => {
    renderApp("/sign-in", { as: "nobody" })
    expect(await microsoftLink()).toHaveAttribute(
      "href",
      "/api/v1/auth/login?return_to=%2F"
    )
  })

  it("carries an encoded relative return_to into the login URL", async () => {
    renderApp(
      `/sign-in?return_to=${encodeURIComponent("/?filter=all&candidate=a b")}`,
      { as: "nobody" }
    )
    expect(await microsoftLink()).toHaveAttribute(
      "href",
      `/api/v1/auth/login?return_to=${encodeURIComponent("/?filter=all&candidate=a%20b")}`
    )
  })

  it.each([
    "https://evil.example/",
    "//evil.example/",
    "/\\evil.example/",
    "javascript:alert(1)",
    "/sign-in?return_to=/",
  ])("ignores an unsafe return_to %s", async (bad) => {
    renderApp(`/sign-in?return_to=${encodeURIComponent(bad)}`, {
      as: "nobody",
    })
    expect(await microsoftLink()).toHaveAttribute(
      "href",
      "/api/v1/auth/login?return_to=%2F"
    )
  })

  it.each([
    [
      "access_denied",
      "Sign-in was cancelled or declined. Try again when you are ready.",
    ],
    [
      "not_assigned",
      "Your account has no access to EmergencySky. Ask your administrator.",
    ],
    [
      "state_mismatch",
      "The sign-in session expired or was started in another tab. Start again.",
    ],
    [
      "server_error",
      "The ground station could not finish signing you in. Try again in a minute.",
    ],
    ["something_new", "Sign-in failed. Try again, or ask your administrator."],
  ])("shows the message for error=%s", async (code, message) => {
    renderApp(`/sign-in?error=${code}`, { as: "nobody" })
    expect(await screen.findByRole("alert")).toHaveTextContent(message)
  })

  it("shows no alert without an error code", async () => {
    renderApp("/sign-in", { as: "nobody" })
    await microsoftLink()
    expect(screen.queryByRole("alert")).not.toBeInTheDocument()
  })

  it("sends a signed-out visitor to sign-in with the current path", async () => {
    const { router } = renderApp("/?filter=all", { as: "nobody" })
    await waitFor(() => expect(router.state.location.pathname).toBe("/sign-in"))
    expect(router.state.location.search).toBe(
      `?return_to=${encodeURIComponent("/?filter=all")}`
    )
    expect(await microsoftLink()).toHaveAttribute(
      "href",
      `/api/v1/auth/login?return_to=${encodeURIComponent("/?filter=all")}`
    )
  })

  it("sends a signed-in operator from sign-in to return_to", async () => {
    const { router } = renderApp(
      `/sign-in?return_to=${encodeURIComponent("/?filter=confirmed")}`
    )
    await waitFor(() => expect(router.state.location.pathname).toBe("/"))
    expect(router.state.location.search).toBe("?filter=confirmed")
    expect(await screen.findByText("Olena Kovalenko")).toBeInTheDocument()
  })

  it("sends a signed-in operator from sign-in to the dashboard by default", async () => {
    const { router } = renderApp("/sign-in")
    await waitFor(() => expect(router.state.location.pathname).toBe("/"))
  })

  it("keeps the access token behind a secondary link while Entra is on", async () => {
    renderApp("/sign-in", { as: "nobody" })
    await microsoftLink()
    expect(screen.queryByLabelText("Access token")).not.toBeInTheDocument()
    await userEvent.click(
      screen.getByRole("button", { name: "Use access token" })
    )
    expect(screen.getByLabelText("Access token")).toBeInTheDocument()
  })

  it("access-token-form is the only way in when Entra is off", async () => {
    db.entra = false
    const { router } = renderApp(
      `/sign-in?return_to=${encodeURIComponent("/?filter=all")}`,
      { as: "nobody" }
    )
    const input = await screen.findByLabelText("Access token")
    expect(
      screen.queryByRole("link", { name: "Sign in with Microsoft" })
    ).not.toBeInTheDocument()

    await userEvent.type(input, "definitely-not-a-valid-token")
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }))
    expect(
      await screen.findByText("Token rejected by the ground station.")
    ).toBeInTheDocument()
    expect(getOperatorToken()).toBeNull()

    await userEvent.clear(input)
    await userEvent.type(input, db.operatorToken)
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }))
    await waitFor(() => expect(router.state.location.pathname).toBe("/"))
    expect(router.state.location.search).toBe("?filter=all")
    expect(getOperatorToken()).toBe(db.operatorToken)
  })
})

describe("account-chip sign-out", () => {
  it("posts the logout with the CSRF header and follows logout_url", async () => {
    renderApp("/")
    await userEvent.click(
      await screen.findByRole("button", { name: "Sign out" })
    )
    await waitFor(() => expect(assignLocation).toHaveBeenCalledWith(LOGOUT_URL))
    const logout = db.requests.find((r) =>
      r.url.endsWith("/api/v1/auth/logout")
    )
    expect(logout?.method).toBe("POST")
    expect(logout?.headers.get("x-requested-with")).toBe("fetch")
  })

  it("drops a static token locally and returns to sign-in", async () => {
    const { router } = renderApp("/", { as: "token" })
    await userEvent.click(
      await screen.findByRole("button", { name: "Sign out" })
    )
    await waitFor(() => expect(router.state.location.pathname).toBe("/sign-in"))
    expect(getOperatorToken()).toBeNull()
    expect(assignLocation).not.toHaveBeenCalled()
    expect(db.requests).toEqual([])
  })
})

describe("sign-in-hero motion", () => {
  const animations: {
    pause: ReturnType<typeof vi.fn>
    play: ReturnType<typeof vi.fn>
  }[] = []
  const original = Element.prototype.animate

  beforeEach(() => {
    animations.length = 0
    Element.prototype.animate = vi.fn(() => {
      const a = { pause: vi.fn(), play: vi.fn(), cancel: vi.fn() }
      animations.push(a)
      return a as unknown as Animation
    })
  })
  afterEach(() => {
    Element.prototype.animate = original
  })

  it("loops the scenario and lets the viewer pause and resume it", async () => {
    renderApp("/sign-in", { as: "nobody" })
    const pause = await screen.findByRole("button", { name: "Pause animation" })
    expect(animations.length).toBeGreaterThan(10)

    await userEvent.click(pause)
    expect(animations.every((a) => a.pause.mock.calls.length > 0)).toBe(true)
    const play = screen.getByRole("button", { name: "Play animation" })

    await userEvent.click(play)
    expect(
      within(play.parentElement!).getByRole("button", {
        name: "Pause animation",
      })
    ).toBeInTheDocument()
  })

  it("stays still and offers no pause control under reduced motion", async () => {
    const matchMedia = window.matchMedia
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: query.includes("reduce"),
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })) as unknown as typeof window.matchMedia
    try {
      renderApp("/sign-in", { as: "nobody" })
      await microsoftLink()
      expect(
        screen.queryByRole("button", { name: "Pause animation" })
      ).not.toBeInTheDocument()
      expect(animations).toEqual([])
    } finally {
      window.matchMedia = matchMedia
    }
  })
})
