import { useCallback } from "react"
import { useSearchParams } from "react-router"

import { Badge } from "@/components/ui/badge"
import { Separator } from "@/components/ui/separator"
import { type QueueFilter, statusOfFilter } from "@/config/paths"
import { team } from "@/config/team"
import { AccountChip } from "@/features/auth/components/account-chip"
import { canReview } from "@/features/auth/utils/roles"
import { CandidateDetail } from "@/features/candidates/components/candidate-detail"
import { CandidateQueue } from "@/features/candidates/components/candidate-queue"
import { DeviceStatus } from "@/features/devices/components/device-status"
import { SituationMap } from "@/features/map/components/situation-map"
import { StatsSummary } from "@/features/stats/components/stats-summary"
import { TeamDialog } from "@/features/team/components/team-dialog"
import { useWhoami } from "@/lib/api/auth/get-whoami"
import { useCandidates } from "@/lib/api/candidates/get-candidates"
import { useSurface } from "@/lib/api/surface/get-surface"
import { useLiveStream } from "@/lib/live-stream"

const FILTERS: QueueFilter[] = [
  "pending_review",
  "all",
  "confirmed",
  "rejected",
]

export default function DashboardRoute() {
  const [params, setParams] = useSearchParams()
  const raw = params.get("filter")
  const filter: QueueFilter = FILTERS.includes(raw as QueueFilter)
    ? (raw as QueueFilter)
    : "pending_review"
  const selected = params.get("candidate")

  const candidates = useCandidates({ status: statusOfFilter(filter) })
  const surface = useSurface()
  const whoami = useWhoami()
  const live = useLiveStream().state

  const update = useCallback(
    (next: { filter?: QueueFilter; candidate?: string | null }) =>
      setParams(
        (prev) => {
          const p = new URLSearchParams(prev)
          if (next.filter !== undefined) {
            if (next.filter === "pending_review") p.delete("filter")
            else p.set("filter", next.filter)
          }
          if (next.candidate !== undefined) {
            if (next.candidate) p.set("candidate", next.candidate)
            else p.delete("candidate")
          }
          return p
        },
        { replace: true }
      ),
    [setParams]
  )

  return (
    <div className="flex h-svh flex-col bg-background text-foreground">
      <header className="flex h-12 shrink-0 items-center gap-4 border-b px-4">
        <span className="font-semibold tracking-wide whitespace-nowrap">
          FIRE POINT{" "}
          <span className="font-normal text-muted-foreground">
            ground station
          </span>
        </span>
        <span className="hidden text-sm whitespace-nowrap text-muted-foreground lg:inline">
          {team.name}
        </span>
        <Separator orientation="vertical" className="h-5" />
        <div className="hidden min-w-0 flex-1 md:block">
          <StatsSummary />
        </div>
        <div className="ml-auto flex items-center gap-3">
          <div className="hidden md:block">
            <DeviceStatus />
          </div>
          <Badge
            variant={live === "live" ? "secondary" : "outline"}
            aria-live="polite"
          >
            {live}
          </Badge>
          <TeamDialog />
          <AccountChip />
        </div>
      </header>

      <main className="grid min-h-0 flex-1 grid-rows-[1fr_1fr] md:grid-cols-[1fr_440px] md:grid-rows-1">
        <section className="relative min-h-0" aria-label="Map">
          <SituationMap
            candidates={candidates.data}
            surface={surface.data}
            selectedKey={selected}
            onSelect={(key) => update({ candidate: key })}
          />
        </section>
        <aside
          className="flex min-h-0 flex-col border-t md:border-t-0 md:border-l"
          aria-label="Queue"
        >
          <CandidateQueue
            filter={filter}
            selectedKey={selected}
            onFilterChange={(f) => update({ filter: f, candidate: null })}
            onSelect={(key) => update({ candidate: key })}
          />
          {selected && (
            <div className="max-h-[60%] min-h-0 overflow-y-auto border-t">
              <CandidateDetail
                candidateKey={selected}
                canReview={canReview(whoami.data)}
              />
            </div>
          )}
        </aside>
      </main>
    </div>
  )
}
