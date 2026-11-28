import { m } from "framer-motion"
import { PanelLeftOpen } from "lucide-react"

import { Button } from "@/components/ui/button"
import type { QueueFilter } from "@/config/paths"
import { useShouldReduceMotion } from "@/hooks/use-should-reduce-motion"
import { DURATION, productive } from "@/lib/motion"
import { cn } from "@/lib/utils"
import { STATUS_SYMBOL_PATH } from "@/utils/symbols"

import type { QueueEntry, QueueSort } from "../utils/queue-entries"
import {
  PANEL_WIDTH_PX,
  PANEL_WIDTH_TRANSITION_CLASS,
  RAIL_WIDTH_PX,
} from "../utils/queue-motion"

import { QueueHeader } from "./queue-header"
import { QueueList } from "./queue-list"
import { QueueTabs } from "./queue-tabs"

export type QueueCounts = Record<QueueFilter, number>

type QueuePanelProps = {
  entries: QueueEntry[]
  isLoading: boolean
  loadFailed: boolean
  onRetry: () => void
  counts: QueueCounts
  filter: QueueFilter
  onFilterChange: (filter: QueueFilter) => void
  sort: QueueSort
  onSortChange: (sort: QueueSort) => void
  selectedKey: string | null
  onSelect: (candidateKey: string) => void
  onOpen: (candidateKey: string) => void
  query: string
  onClearQuery: () => void
  collapsed: boolean
  onCollapsedChange: (collapsed: boolean) => void
}

function QueueRail({
  count,
  onExpand,
}: {
  count: number
  onExpand: () => void
}) {
  return (
    <div className="flex flex-col items-center gap-2 pt-3">
      <Button
        type="button"
        variant="outline"
        size="icon-xs"
        onClick={onExpand}
        aria-label="Expand detections"
        className="size-6 rounded-xs border-hairline bg-transparent text-text-2 dark:bg-transparent"
      >
        <PanelLeftOpen className="size-3.5" />
      </Button>
      <span className="text-[13px] leading-[18px] text-text-1 tabular-nums">
        {count}
        <span className="sr-only"> to review</span>
      </span>
      <svg aria-hidden viewBox="0 0 24 24" className="size-2.5">
        <path
          d={STATUS_SYMBOL_PATH.pending_review}
          className="fill-none stroke-status-pending"
          strokeWidth={2.4}
        />
      </svg>
    </div>
  )
}

export function QueuePanel({
  entries,
  isLoading,
  loadFailed,
  onRetry,
  counts,
  filter,
  onFilterChange,
  sort,
  onSortChange,
  selectedKey,
  onSelect,
  onOpen,
  query,
  onClearQuery,
  collapsed,
  onCollapsedChange,
}: QueuePanelProps) {
  const reduceMotion = useShouldReduceMotion()
  const hasRows = entries.length > 0
  const contentFade = reduceMotion
    ? { duration: 0 }
    : productive(DURATION.toggle)
  return (
    <aside
      aria-label="Detections"
      style={{ width: collapsed ? RAIL_WIDTH_PX : PANEL_WIDTH_PX }}
      className={cn(
        "relative flex h-full shrink-0 flex-col overflow-hidden border-r border-hairline bg-surface-1",
        PANEL_WIDTH_TRANSITION_CLASS
      )}
    >
      {collapsed ? (
        <m.div
          key="rail"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={contentFade}
        >
          <QueueRail
            count={counts.pending_review}
            onExpand={() => onCollapsedChange(false)}
          />
        </m.div>
      ) : (
        <m.div
          key="panel"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={contentFade}
          className="flex min-h-0 w-[360px] flex-1 flex-col"
        >
          <QueueHeader
            showSort={hasRows}
            sort={sort}
            onSortChange={onSortChange}
            onCollapse={() => onCollapsedChange(true)}
          />
          <QueueTabs
            filter={filter}
            counts={counts}
            onFilterChange={onFilterChange}
          />
          <QueueList
            entries={entries}
            isLoading={isLoading}
            loadFailed={loadFailed}
            onRetry={onRetry}
            filter={filter}
            selectedKey={selectedKey}
            onSelect={onSelect}
            onOpen={onOpen}
            query={query}
            onClearQuery={onClearQuery}
          />
        </m.div>
      )}
    </aside>
  )
}
