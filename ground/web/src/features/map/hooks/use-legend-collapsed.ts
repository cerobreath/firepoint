import { useCallback, useState } from "react"

export const LEGEND_COLLAPSED_STORAGE_KEY = "es-map-legend-collapsed"

const readCollapsed = () => {
  try {
    return localStorage.getItem(LEGEND_COLLAPSED_STORAGE_KEY) === "true"
  } catch {
    return false
  }
}

export function useLegendCollapsed() {
  const [collapsed, setCollapsedState] = useState(readCollapsed)
  const setCollapsed = useCallback((next: boolean) => {
    setCollapsedState(next)
    try {
      localStorage.setItem(LEGEND_COLLAPSED_STORAGE_KEY, String(next))
    } catch {
      return
    }
  }, [])
  return [collapsed, setCollapsed] as const
}
