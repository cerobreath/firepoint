import { PanelRightClose, PanelRightOpen } from "lucide-react"
import { useCallback, useEffect, useMemo } from "react"

import { Button } from "@/components/ui/button"
import { canReview } from "@/features/auth/utils/roles"
import { CandidateDetail } from "@/features/candidates/components/candidate-detail"
import { SituationMap } from "@/features/map/components/situation-map"
import {
  type QueueCounts,
  QueuePanel,
} from "@/features/queue/components/queue-panel"
import { useWorkspaceParams } from "@/features/queue/hooks/use-workspace-params"
import {
  buildQueueEntries,
  formatRank,
  leadOf,
} from "@/features/queue/utils/queue-entries"
import {
  PANEL_WIDTH_PX,
  PANEL_WIDTH_TRANSITION_CLASS,
  RAIL_WIDTH_PX,
} from "@/features/queue/utils/queue-motion"
import { useSearchQuery } from "@/hooks/use-search-query"
import { useWhoami } from "@/lib/api/auth/get-whoami"
import { useCandidate } from "@/lib/api/candidates/get-candidate"
import { useCandidates } from "@/lib/api/candidates/get-candidates"
import { useStats } from "@/lib/api/stats/get-stats"
import { useSurface } from "@/lib/api/surface/get-surface"
import { cn } from "@/lib/utils"
import type { Candidate, Stats } from "@/types/api"

type DetailColumnProps = {
  candidateKey: string | null
  collapsed: boolean
  onCollapsedChange: (collapsed: boolean) => void
  onSelectCandidate: (key: string) => void
}

const railButtonClass =
  "size-6 rounded-xs border-hairline bg-transparent text-text-2 dark:bg-transparent"

function LegacyDetailColumn({
  candidateKey,
  collapsed,
  onCollapsedChange,
}: DetailColumnProps) {
  const whoami = useWhoami()
  const candidate = useCandidate({
    candidateKey: candidateKey ?? "",
    queryConfig: { enabled: !!candidateKey },
  })
  const showRail = collapsed || !candidateKey
  const rank = candidate.data?.properties.rank
  return (
    <aside
      aria-label="Detection detail"
      style={{ width: showRail ? RAIL_WIDTH_PX : PANEL_WIDTH_PX }}
      className={cn(
        "flex h-full shrink-0 flex-col overflow-hidden border-l border-hairline bg-surface-1",
        PANEL_WIDTH_TRANSITION_CLASS
      )}
    >
      {showRail ? (
        <div className="flex flex-col items-center gap-2 pt-3">
          <Button
            type="button"
            variant="outline"
            size="icon-xs"
            onClick={() => onCollapsedChange(false)}
            disabled={!candidateKey}
            aria-label="Expand detail"
            className={railButtonClass}
          >
            <PanelRightOpen className="size-3.5" />
          </Button>
          {rank !== undefined && (
            <span className="text-[13px] leading-4 text-text-2 tabular-nums">
              {formatRank(rank)}
            </span>
          )}
        </div>
      ) : (
        <div className="flex min-h-0 w-[360px] flex-1 flex-col">
          <div className="flex h-12 shrink-0 items-center justify-end px-4">
            <Button
              type="button"
              variant="outline"
              size="icon-xs"
              onClick={() => onCollapsedChange(true)}
              aria-label="Collapse detail"
              className={railButtonClass}
            >
              <PanelRightClose className="size-3.5" />
            </Button>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto">
            {candidateKey && (
              <CandidateDetail
                candidateKey={candidateKey}
                canReview={canReview(whoami.data)}
              />
            )}
          </div>
        </div>
      )}
    </aside>
  )
}

const countsOf = (
  stats: Stats | undefined,
  candidates: Candidate[]
): QueueCounts => {
  if (stats)
    return {
      pending_review: stats.pending,
      all: stats.candidates,
      confirmed: stats.confirmed,
      rejected: stats.rejected,
    }
  const count = (status: Candidate["properties"]["status"]) =>
    candidates.filter((c) => c.properties.status === status).length
  return {
    pending_review: count("pending_review"),
    all: candidates.length,
    confirmed: count("confirmed"),
    rejected: count("rejected"),
  }
}

const NO_CANDIDATES: Candidate[] = []

export default function DashboardRoute() {
  const [workspace, update] = useWorkspaceParams()
  const [query, setQuery] = useSearchQuery()
  const candidates = useCandidates()
  const stats = useStats()
  const surface = useSurface()

  const all = candidates.data?.features ?? NO_CANDIDATES
  const entries = useMemo(
    () =>
      buildQueueEntries(all, {
        filter: workspace.filter,
        sort: workspace.sort,
        query,
      }),
    [all, workspace.filter, workspace.sort, query]
  )
  const firstKey = entries.length > 0 ? leadOf(entries[0]).id : null

  useEffect(() => {
    if (!workspace.candidate && firstKey) update({ candidate: firstKey })
  }, [workspace.candidate, firstKey, update])

  const select = useCallback(
    (candidate: string) => update({ candidate }),
    [update]
  )
  const open = useCallback(
    (candidate: string) => update({ candidate, paneCollapsed: false }),
    [update]
  )

  return (
    <div className="flex h-full min-h-0 bg-surface-0 text-text-1">
      <QueuePanel
        entries={entries}
        isLoading={candidates.isPending}
        counts={countsOf(stats.data, all)}
        filter={workspace.filter}
        onFilterChange={(filter) => update({ filter })}
        sort={workspace.sort}
        onSortChange={(sort) => update({ sort })}
        selectedKey={workspace.candidate}
        onSelect={select}
        onOpen={open}
        query={query}
        onClearQuery={() => setQuery("")}
        collapsed={workspace.queueCollapsed}
        onCollapsedChange={(queueCollapsed) => update({ queueCollapsed })}
      />
      <section aria-label="Map" className="relative min-w-0 flex-1">
        <SituationMap
          candidates={candidates.data?.features}
          surface={surface.data}
          selectedKey={workspace.candidate}
          onSelect={open}
        />
      </section>
      <LegacyDetailColumn
        candidateKey={workspace.candidate}
        collapsed={workspace.paneCollapsed}
        onCollapsedChange={(paneCollapsed) => update({ paneCollapsed })}
        onSelectCandidate={select}
      />
    </div>
  )
}
