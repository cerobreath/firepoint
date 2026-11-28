import { act, renderHook } from "@testing-library/react"
import type { ReactNode } from "react"
import { afterEach, beforeEach, describe, expect, it } from "vitest"

import { ThemeProvider } from "@/components/theme-provider"
import {
  THEME_BOOTSTRAP_SCRIPT,
  THEME_STORAGE_KEY,
} from "@/lib/theme-bootstrap"

import { DEFAULT_COLOR_SCHEME, useAppTheme } from "../use-app-theme"

const wrapper = ({ children }: { children: ReactNode }) => (
  <ThemeProvider
    defaultTheme={DEFAULT_COLOR_SCHEME}
    storageKey={THEME_STORAGE_KEY}
  >
    {children}
  </ThemeProvider>
)

function installSystemScheme(prefersDark: boolean) {
  const listeners = new Set<() => void>()
  const scheme = { dark: prefersDark }
  const original = window.matchMedia
  window.matchMedia = ((query: string) => ({
    get matches() {
      return query === "(prefers-color-scheme: dark)" && scheme.dark
    },
    media: query,
    onchange: null,
    addEventListener: (_: string, listener: () => void) =>
      listeners.add(listener),
    removeEventListener: (_: string, listener: () => void) =>
      listeners.delete(listener),
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia
  return {
    change(nextDark: boolean) {
      scheme.dark = nextDark
      act(() => listeners.forEach((listener) => listener()))
    },
    restore() {
      window.matchMedia = original
    },
  }
}

let system: ReturnType<typeof installSystemScheme>

const resetRoot = () =>
  document.documentElement.classList.remove("dark", "light")

describe("useAppTheme", () => {
  beforeEach(() => {
    localStorage.removeItem(THEME_STORAGE_KEY)
    resetRoot()
    system = installSystemScheme(true)
  })
  afterEach(() => system.restore())

  it("follows the system by default", () => {
    const { result } = renderHook(() => useAppTheme(), { wrapper })
    expect(result.current.preference).toBe("system")
    expect(result.current.theme).toBe("night")
    expect(document.documentElement).toHaveClass("dark")
  })

  it("switches live when the system scheme changes", () => {
    const { result } = renderHook(() => useAppTheme(), { wrapper })
    system.change(false)
    expect(result.current.theme).toBe("day")
    expect(document.documentElement).toHaveClass("light")
    expect(document.documentElement).not.toHaveClass("dark")
    system.change(true)
    expect(result.current.theme).toBe("night")
    expect(document.documentElement).toHaveClass("dark")
  })

  it("ignores system changes once the operator picks day or night", () => {
    const { result } = renderHook(() => useAppTheme(), { wrapper })
    act(() => result.current.setTheme("night"))
    system.change(false)
    expect(result.current.theme).toBe("night")
    expect(document.documentElement).toHaveClass("dark")
  })

  it("switches to day, applies the light class and persists it", () => {
    const { result } = renderHook(() => useAppTheme(), { wrapper })
    act(() => result.current.setTheme("day"))
    expect(result.current.theme).toBe("day")
    expect(result.current.preference).toBe("day")
    expect(document.documentElement).toHaveClass("light")
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("light")
  })

  it("keeps the chosen preference across a reload", () => {
    const first = renderHook(() => useAppTheme(), { wrapper })
    act(() => first.result.current.setTheme("day"))
    first.unmount()
    const reloaded = renderHook(() => useAppTheme(), { wrapper })
    expect(reloaded.result.current.preference).toBe("day")
    act(() => reloaded.result.current.setTheme("system"))
    reloaded.unmount()
    const again = renderHook(() => useAppTheme(), { wrapper })
    expect(again.result.current.preference).toBe("system")
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("system")
  })
})

describe("theme bootstrap injected into index.html", () => {
  const bootstrap = () => new Function(THEME_BOOTSTRAP_SCRIPT)()

  beforeEach(() => {
    localStorage.removeItem(THEME_STORAGE_KEY)
    resetRoot()
  })
  afterEach(() => system.restore())

  it("paints the system scheme before React mounts", () => {
    system = installSystemScheme(false)
    bootstrap()
    expect(document.documentElement).toHaveClass("light")
  })

  it("paints the stored choice over the system scheme", () => {
    system = installSystemScheme(false)
    localStorage.setItem(THEME_STORAGE_KEY, "dark")
    bootstrap()
    expect(document.documentElement).toHaveClass("dark")
  })
})
