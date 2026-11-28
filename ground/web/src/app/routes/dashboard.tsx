import { useCallback, useEffect, useMemo } from "react"

import { DetailPane } from "@/features/detail/components/detail-pane"
import { SituationMap } from "@/features/map/components/situation-map"
import {
  type QueueCounts,
  QueuePanel,
} from "@/features/queue/components/queue-panel"
import { useWorkspaceParams } from "@/features/queue/hooks/use-workspace-params"
import { buildQueueEntries, leadOf } from "@/features/queue/utils/queue-entries"
import { usePrefetchCandidateDetails } from "@/hooks/use-prefetch-candidate-details"
import { useSearchQuery } from "@/hooks/use-search-query"
import { useCandidates } from "@/lib/api/candidates/get-candidates"
import { useStats } from "@/lib/api/stats/get-stats"
import { useSurface } from "@/lib/api/surface/get-surface"
import type { Candidate, Stats } from "@/types/api"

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
  usePrefetchCandidateDetails(
    useMemo(
      () => (candidates.data?.features ?? []).map((feature) => feature.id),
      [candidates.data]
    )
  )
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
        loadFailed={candidates.isError && candidates.data === undefined}
        onRetry={() => void candidates.refetch()}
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
      <DetailPane
        candidateKey={workspace.candidate}
        collapsed={workspace.paneCollapsed}
        onCollapsedChange={(paneCollapsed) => update({ paneCollapsed })}
        onSelectCandidate={select}
      />
    </div>
  )
}
