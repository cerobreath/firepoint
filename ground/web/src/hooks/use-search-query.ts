import { useCallback } from "react"
import { useSearchParams } from "react-router"

export const SEARCH_PARAM = "q"

export function useSearchQuery() {
  const [params, setParams] = useSearchParams()
  const query = params.get(SEARCH_PARAM) ?? ""
  const setQuery = useCallback(
    (next: string) =>
      setParams(
        () => {
          const updated = new URLSearchParams(window.location.search)
          if (next) updated.set(SEARCH_PARAM, next)
          else updated.delete(SEARCH_PARAM)
          return updated
        },
        { replace: true }
      ),
    [setParams]
  )
  return [query, setQuery] as const
}
