import { useCallback, useMemo } from "react"
import { useSearchParams } from "react-router"

import type { QueueFilter } from "@/config/paths"

import { isQueueSort, type QueueSort } from "../utils/queue-entries"

const QUEUE_FILTERS: QueueFilter[] = [
  "pending_review",
  "all",
  "confirmed",
  "rejected",
]

export const WORKSPACE_PARAM = {
  filter: "filter",
  sort: "sort",
  candidate: "candidate",
  queue: "queue",
  pane: "pane",
} as const

export const COLLAPSED = "collapsed"

const DEFAULT_FILTER: QueueFilter = "pending_review"
const DEFAULT_SORT: QueueSort = "score"

const asFilter = (raw: string | null): QueueFilter =>
  QUEUE_FILTERS.find((filter) => filter === raw) ?? DEFAULT_FILTER

const asSort = (raw: string | null): QueueSort =>
  raw && isQueueSort(raw) ? raw : DEFAULT_SORT

export type WorkspaceState = {
  filter: QueueFilter
  sort: QueueSort
  candidate: string | null
  queueCollapsed: boolean
  paneCollapsed: boolean
}

export type WorkspaceUpdate = Partial<WorkspaceState>

export const readWorkspace = (params: URLSearchParams): WorkspaceState => ({
  filter: asFilter(params.get(WORKSPACE_PARAM.filter)),
  sort: asSort(params.get(WORKSPACE_PARAM.sort)),
  candidate: params.get(WORKSPACE_PARAM.candidate),
  queueCollapsed: params.get(WORKSPACE_PARAM.queue) === COLLAPSED,
  paneCollapsed: params.get(WORKSPACE_PARAM.pane) === COLLAPSED,
})

const setOrDelete = (
  params: URLSearchParams,
  name: string,
  value: string | null
) => {
  if (value === null) params.delete(name)
  else params.set(name, value)
}

export const writeWorkspace = (
  previous: URLSearchParams,
  update: WorkspaceUpdate
) => {
  const next = new URLSearchParams(previous)
  if (update.filter !== undefined)
    setOrDelete(
      next,
      WORKSPACE_PARAM.filter,
      update.filter === DEFAULT_FILTER ? null : update.filter
    )
  if (update.sort !== undefined)
    setOrDelete(
      next,
      WORKSPACE_PARAM.sort,
      update.sort === DEFAULT_SORT ? null : update.sort
    )
  if (update.candidate !== undefined)
    setOrDelete(next, WORKSPACE_PARAM.candidate, update.candidate)
  if (update.queueCollapsed !== undefined)
    setOrDelete(
      next,
      WORKSPACE_PARAM.queue,
      update.queueCollapsed ? COLLAPSED : null
    )
  if (update.paneCollapsed !== undefined)
    setOrDelete(
      next,
      WORKSPACE_PARAM.pane,
      update.paneCollapsed ? COLLAPSED : null
    )
  return next
}

export function useWorkspaceParams() {
  const [params, setParams] = useSearchParams()
  const state = useMemo(() => readWorkspace(params), [params])
  const update = useCallback(
    (next: WorkspaceUpdate) =>
      setParams((previous) => writeWorkspace(previous, next), {
        replace: true,
      }),
    [setParams]
  )
  return [state, update] as const
}
