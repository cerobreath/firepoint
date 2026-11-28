import { type ReactNode, useEffect, useRef, useState } from "react"

import { Button } from "@/components/ui/button"
import { useSearchQuery } from "@/hooks/use-search-query"
import { useCandidates } from "@/lib/api/candidates/get-candidates"
import { readMapViewport } from "@/lib/map-viewport"

import { useDelayedFlag } from "../hooks/use-delayed-flag"
import { useListParams } from "../hooks/use-list-params"
import { DEFAULT_TAB } from "../utils/list-params"
import {
  countByTab,
  matchesQuery,
  matchesSensors,
  matchesTab,
  sortCandidates,
} from "../utils/list-rows"

import { DetectionsTable } from "./detections-table"
import { ListToolbar } from "./list-toolbar"

export const SKELETON_DELAY_MS = 1000

const isTypingTarget = (target: EventTarget | null) =>
  target instanceof HTMLElement &&
  (target.isContentEditable ||
    !!target.closest("input, textarea, select, [contenteditable='true']"))

const STEP: Partial<Record<string, number>> = { ArrowDown: 1, ArrowUp: -1 }

function TableMessage({ children }: { children: ReactNode }) {
  return (
    <div className="absolute inset-x-0 top-8 bottom-0 flex flex-col items-center justify-center gap-3 pb-[110px] text-center">
      {children}
    </div>
  )
}

type ListViewProps = {
  renderDetail: (candidateKey: string) => ReactNode
}

export function ListView({ renderDetail }: ListViewProps) {
  const params = useListParams()
  const [query] = useSearchQuery()
  const [mapViewport] = useState(readMapViewport)
  const bbox = params.inMapView && mapViewport ? mapViewport : undefined
  const candidates = useCandidates({ bbox })
  const tableArea = useRef<HTMLDivElement>(null)

  const matching = (candidates.data?.features ?? []).filter(
    (candidate) =>
      matchesSensors(candidate, params.sensors) &&
      matchesQuery(candidate, query)
  )
  const counts = candidates.data ? countByTab(matching) : null
  const rows = sortCandidates(
    matching.filter((candidate) => matchesTab(candidate, params.tab)),
    params.sort
  )
  const selectedKey = params.selectedKey ?? rows[0]?.id ?? null
  const filtersActive =
    params.tab !== DEFAULT_TAB ||
    params.sensors.length > 0 ||
    !!bbox ||
    query.trim() !== ""
  const skeleton = useDelayedFlag(candidates.isPending, SKELETON_DELAY_MS)
  const { select } = params

  useEffect(() => {
    const moveSelection = (event: KeyboardEvent) => {
      const step = STEP[event.key]
      if (!step || event.altKey || event.metaKey || event.ctrlKey) return
      if (isTypingTarget(event.target) || rows.length === 0) return
      event.preventDefault()
      const current = rows.findIndex((row) => row.id === selectedKey)
      const nextIndex =
        current === -1
          ? 0
          : Math.min(rows.length - 1, Math.max(0, current + step))
      const next = rows[nextIndex]
      select(next.id)
      const element = tableArea.current?.querySelector<HTMLElement>(
        `[data-candidate-key="${next.id}"]`
      )
      element?.focus({ preventScroll: true })
      element?.scrollIntoView({ block: "nearest" })
    }
    window.addEventListener("keydown", moveSelection)
    return () => window.removeEventListener("keydown", moveSelection)
  }, [rows, selectedKey, select])

  const message = (() => {
    if (candidates.isError)
      return (
        <TableMessage>
          <p className="text-[15px] leading-[18px] text-text-1">
            Detections could not be loaded.
          </p>
          <Button
            variant="ghost"
            onClick={() => candidates.refetch()}
            className="h-8 rounded-xs px-3 text-[15px] font-normal text-primary hover:bg-surface-2 hover:text-primary"
          >
            Try again
          </Button>
        </TableMessage>
      )
    if (!candidates.data || rows.length > 0) return null
    if (!filtersActive)
      return (
        <TableMessage>
          <p className="text-[15px] leading-[18px] text-text-1">
            Nothing to review
          </p>
        </TableMessage>
      )
    return (
      <TableMessage>
        <p className="text-[15px] leading-[18px] text-text-1">
          No detections match these filters
        </p>
        <Button
          variant="ghost"
          onClick={params.clearFilters}
          className="h-8 w-[120px] rounded-xs text-[15px] font-normal text-primary hover:bg-surface-2 hover:text-primary"
        >
          Clear filters
        </Button>
      </TableMessage>
    )
  })()

  return (
    <div className="flex h-full min-h-0">
      <section
        aria-labelledby="detections-list-title"
        className="flex min-w-0 flex-1 flex-col bg-surface-1"
      >
        <h1 id="detections-list-title" className="sr-only">
          Detections list
        </h1>
        <ListToolbar
          tab={params.tab}
          counts={counts}
          sensors={params.sensors}
          inMapView={params.inMapView}
          mapViewAvailable={mapViewport !== null}
          onTabChange={params.setTab}
          onSensorsChange={params.setSensors}
          onInMapViewChange={params.setInMapView}
        />
        <div
          ref={tableArea}
          className="relative min-h-0 flex-1 overflow-auto [&>[data-slot=table-container]]:overflow-visible"
        >
          <DetectionsTable
            rows={rows}
            showStatus={params.tab === "all"}
            skeleton={skeleton}
            sort={params.sort}
            onSort={params.sortBy}
            selectedKey={selectedKey}
            onSelect={select}
          />
          {message}
        </div>
      </section>
      {selectedKey && (
        <aside
          aria-label="Detection detail"
          className="w-[360px] shrink-0 overflow-y-auto border-l border-hairline bg-surface-1"
        >
          {renderDetail(selectedKey)}
        </aside>
      )}
    </div>
  )
}
