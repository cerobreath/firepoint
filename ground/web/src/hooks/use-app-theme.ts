import { useCallback } from "react"

import { useTheme } from "@/components/theme-provider"

export type AppTheme = "night" | "day"

export const THEME_STORAGE_KEY = "es-theme"

export const DEFAULT_COLOR_SCHEME = "dark"

const colorSchemeOf = (theme: AppTheme) => (theme === "day" ? "light" : "dark")

export function useAppTheme() {
  const { theme, setTheme } = useTheme()
  const setAppTheme = useCallback(
    (next: AppTheme) => setTheme(colorSchemeOf(next)),
    [setTheme]
  )
  const appTheme: AppTheme = theme === "light" ? "day" : "night"
  return { theme: appTheme, setTheme: setAppTheme }
}
