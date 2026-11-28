import { act, renderHook } from "@testing-library/react"
import type { ReactNode } from "react"
import { beforeEach, describe, expect, it } from "vitest"

import { ThemeProvider } from "@/components/theme-provider"

import {
  DEFAULT_COLOR_SCHEME,
  THEME_STORAGE_KEY,
  useAppTheme,
} from "../use-app-theme"

const wrapper = ({ children }: { children: ReactNode }) => (
  <ThemeProvider
    defaultTheme={DEFAULT_COLOR_SCHEME}
    storageKey={THEME_STORAGE_KEY}
  >
    {children}
  </ThemeProvider>
)

describe("useAppTheme", () => {
  beforeEach(() => localStorage.removeItem(THEME_STORAGE_KEY))

  it("defaults to night on the dark class", () => {
    const { result } = renderHook(() => useAppTheme(), { wrapper })
    expect(result.current.theme).toBe("night")
    expect(document.documentElement).toHaveClass("dark")
  })

  it("switches to day, applies the light class and persists it", () => {
    const { result } = renderHook(() => useAppTheme(), { wrapper })
    act(() => result.current.setTheme("day"))
    expect(result.current.theme).toBe("day")
    expect(document.documentElement).toHaveClass("light")
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("light")
  })

  it("restores the stored theme", () => {
    localStorage.setItem(THEME_STORAGE_KEY, "light")
    const { result } = renderHook(() => useAppTheme(), { wrapper })
    expect(result.current.theme).toBe("day")
  })
})
