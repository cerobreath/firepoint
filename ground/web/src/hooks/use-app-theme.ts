import { useCallback, useSyncExternalStore } from "react"

import { useTheme } from "@/components/theme-provider"
import { COLOR_SCHEME_QUERY } from "@/lib/theme-bootstrap"

export type AppTheme = "night" | "day"
export type ThemePreference = AppTheme | "system"

export const DEFAULT_COLOR_SCHEME = "system"

type ColorScheme = "dark" | "light" | "system"

const colorSchemeOf = (preference: ThemePreference): ColorScheme =>
  preference === "system" ? "system" : preference === "day" ? "light" : "dark"

const preferenceOf = (scheme: ColorScheme): ThemePreference =>
  scheme === "system" ? "system" : scheme === "light" ? "day" : "night"

const subscribeToSystemScheme = (onChange: () => void) => {
  const query = window.matchMedia(COLOR_SCHEME_QUERY)
  query.addEventListener("change", onChange)
  return () => query.removeEventListener("change", onChange)
}

const systemPrefersDark = () => window.matchMedia(COLOR_SCHEME_QUERY).matches

const assumeDarkOutsideBrowser = () => true

export function useAppTheme() {
  const { theme: scheme, setTheme: setScheme } = useTheme()
  const systemDark = useSyncExternalStore(
    subscribeToSystemScheme,
    systemPrefersDark,
    assumeDarkOutsideBrowser
  )
  const preference = preferenceOf(scheme)
  const theme: AppTheme =
    preference === "system" ? (systemDark ? "night" : "day") : preference
  const setTheme = useCallback(
    (next: ThemePreference) => setScheme(colorSchemeOf(next)),
    [setScheme]
  )
  return { theme, preference, setTheme }
}
