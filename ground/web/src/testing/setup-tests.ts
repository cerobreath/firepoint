import "@testing-library/jest-dom/vitest"

import { cleanup, configure } from "@testing-library/react"
import { afterAll, afterEach, beforeAll, vi } from "vitest"

import { resetStationReachability } from "@/lib/station-reachability"

import { server } from "./mocks/server"

configure({ asyncUtilTimeout: 5_000 })

beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" })
  if (typeof window !== "undefined") {
    window.ResizeObserver ??= class {
      observe() {}
      unobserve() {}
      disconnect() {}
    } as unknown as typeof ResizeObserver
    window.matchMedia ??= vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }))
    Element.prototype.scrollIntoView ??= vi.fn()
    globalThis.EventSource ??= class {
      onerror: (() => void) | null = null
      addEventListener() {}
      close() {}
    } as unknown as typeof EventSource
  }
})
afterEach(() => {
  resetStationReachability()
  server.resetHandlers()
  cleanup()
})
afterAll(() => server.close())
