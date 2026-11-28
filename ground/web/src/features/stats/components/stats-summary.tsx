import { Skeleton } from "@/components/ui/skeleton"
import { useStats } from "@/lib/api/stats/get-stats"
import { timeAgo } from "@/utils/format"

export function StatsSummary() {
  const stats = useStats()
  if (!stats.data) return <Skeleton className="h-4 w-80" />
  const s = stats.data
  const items = [
    [s.candidates, "candidates"],
    [s.pending, "pending"],
    [s.evidence, "evidence"],
  ] as const
  return (
    <div
      className="flex items-center gap-4 text-sm text-muted-foreground"
      aria-label="Queue statistics"
    >
      {items.map(([n, label]) => (
        <span key={label}>
          <b className="text-foreground tabular-nums">{n}</b> {label}
        </span>
      ))}
      <span>
        last ingest <b className="text-foreground">{timeAgo(s.last_ingest)}</b>
      </span>
    </div>
  )
}
