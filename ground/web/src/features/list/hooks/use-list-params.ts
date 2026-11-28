import { useCallback } from "react"
import { useSearchParams } from "react-router"

import { SEARCH_PARAM } from "@/hooks/use-search-query"

import {
  DEFAULT_SORT,
  DEFAULT_TAB,
  LIST_PARAM,
  type ListTab,
  nextSort,
  parseSensors,
  parseSort,
  parseTab,
  type SensorFilter,
  SENSOR_FILTERS,
  type SortKey,
} from "../utils/list-params"

export function useListParams() {
  const [params, setParams] = useSearchParams()
  const tab = parseTab(params.get(LIST_PARAM.tab))
  const sensors = parseSensors(params.get(LIST_PARAM.sensors))
  const inMapView = params.get(LIST_PARAM.inMapView) === "1"
  const sort = parseSort(
    params.get(LIST_PARAM.sort),
    params.get(LIST_PARAM.direction)
  )
  const selectedKey = params.get(LIST_PARAM.candidate)

  const update = useCallback(
    (mutate: (next: URLSearchParams) => void) =>
      setParams(
        (previous) => {
          const next = new URLSearchParams(previous)
          mutate(next)
          return next
        },
        { replace: true }
      ),
    [setParams]
  )

  const setTab = useCallback(
    (next: ListTab) =>
      update((p) => {
        if (next === DEFAULT_TAB) p.delete(LIST_PARAM.tab)
        else p.set(LIST_PARAM.tab, next)
      }),
    [update]
  )

  const setSensors = useCallback(
    (next: readonly SensorFilter[]) =>
      update((p) => {
        const ordered = SENSOR_FILTERS.filter((s) => next.includes(s))
        if (ordered.length) p.set(LIST_PARAM.sensors, ordered.join(","))
        else p.delete(LIST_PARAM.sensors)
      }),
    [update]
  )

  const setInMapView = useCallback(
    (on: boolean) =>
      update((p) => {
        if (on) p.set(LIST_PARAM.inMapView, "1")
        else p.delete(LIST_PARAM.inMapView)
      }),
    [update]
  )

  const sortBy = useCallback(
    (key: SortKey) =>
      update((p) => {
        const current = parseSort(
          p.get(LIST_PARAM.sort),
          p.get(LIST_PARAM.direction)
        )
        const next = nextSort(current, key)
        const isDefault =
          next.key === DEFAULT_SORT.key &&
          next.direction === DEFAULT_SORT.direction
        if (isDefault) {
          p.delete(LIST_PARAM.sort)
          p.delete(LIST_PARAM.direction)
        } else {
          p.set(LIST_PARAM.sort, next.key)
          p.set(LIST_PARAM.direction, next.direction)
        }
      }),
    [update]
  )

  const select = useCallback(
    (key: string) => update((p) => p.set(LIST_PARAM.candidate, key)),
    [update]
  )

  const clearFilters = useCallback(
    () =>
      update((p) => {
        p.delete(LIST_PARAM.tab)
        p.delete(LIST_PARAM.sensors)
        p.delete(LIST_PARAM.inMapView)
        p.delete(SEARCH_PARAM)
      }),
    [update]
  )

  return {
    tab,
    sensors,
    inMapView,
    sort,
    selectedKey,
    setTab,
    setSensors,
    setInMapView,
    sortBy,
    select,
    clearFilters,
  }
}
