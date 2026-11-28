import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyTitle,
} from "@/components/ui/empty"
import {
  Item,
  ItemActions,
  ItemContent,
  ItemDescription,
  ItemGroup,
  ItemMedia,
  ItemTitle,
} from "@/components/ui/item"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { type QueueFilter, statusOfFilter } from "@/config/paths"
import { useCandidates } from "@/lib/api/candidates/get-candidates"
import type { MonteCarlo } from "@/types/api"
import {
  formatUtc,
  pct,
  placeLabel,
  SENSOR_LABEL,
  STATUS_LABEL,
} from "@/utils/format"

const FILTERS: { value: QueueFilter; label: string }[] = [
  { value: "pending_review", label: "Pending" },
  { value: "all", label: "All" },
  { value: "confirmed", label: "Confirmed" },
  { value: "rejected", label: "Rejected" },
]

type CandidateQueueProps = {
  filter: QueueFilter
  selectedKey: string | null
  onFilterChange: (filter: QueueFilter) => void
  onSelect: (candidateKey: string) => void
}

function RobustnessBadge({ mc }: { mc: MonteCarlo | null }) {
  if (!mc) return <Badge variant="outline">MC …</Badge>
  const variant =
    mc.top_n_rate >= 0.8
      ? "secondary"
      : mc.top_n_rate >= 0.5
        ? "outline"
        : "destructive"
  return (
    <Badge
      variant={variant}
      title={`top-${mc.top_n} in ${pct(mc.top_n_rate)} of ${mc.draws} Monte Carlo draws`}
    >
      top{mc.top_n} {pct(mc.top_n_rate)}
    </Badge>
  )
}

export function CandidateQueue({
  filter,
  selectedKey,
  onFilterChange,
  onSelect,
}: CandidateQueueProps) {
  const candidates = useCandidates({ status: statusOfFilter(filter) })

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <Tabs
        value={filter}
        onValueChange={(v) => onFilterChange(v as QueueFilter)}
        className="px-3 pt-3"
      >
        <TabsList aria-label="Queue filter" className="w-full">
          {FILTERS.map((f) => (
            <TabsTrigger key={f.value} value={f.value}>
              {f.label}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>

      <ScrollArea className="min-h-0 flex-1">
        {candidates.isPending ? (
          <div className="flex flex-col gap-2 p-3" aria-busy="true">
            {Array.from({ length: 6 }, (_, i) => (
              <Skeleton key={i} className="h-16 w-full" />
            ))}
          </div>
        ) : candidates.data?.features.length ? (
          <ItemGroup className="gap-1 p-2" aria-label="Inspection queue">
            {candidates.data.features.map(({ id, properties: p }) => (
              <Item
                key={id}
                asChild
                size="sm"
                variant={id === selectedKey ? "muted" : "default"}
              >
                <Button
                  variant="ghost"
                  className="h-auto w-full justify-start text-left"
                  aria-pressed={id === selectedKey}
                  onClick={() => onSelect(id)}
                >
                  <ItemMedia className="w-8 text-lg font-semibold text-muted-foreground tabular-nums">
                    {p.rank}
                  </ItemMedia>
                  <ItemContent className="min-w-0">
                    <ItemTitle className="truncate">
                      {placeLabel(p.centroid, p.nearest_site)}
                    </ItemTitle>
                    <ItemDescription className="truncate">
                      {formatUtc(p.last_observed)} · ±
                      {Math.round(p.position_uncertainty_m)} m ·{" "}
                      {STATUS_LABEL[p.status]}
                    </ItemDescription>
                    <div className="flex flex-wrap gap-1">
                      {p.sensors.map((s) => (
                        <Badge key={s} variant="outline">
                          {SENSOR_LABEL[s]}
                        </Badge>
                      ))}
                    </div>
                  </ItemContent>
                  <ItemActions className="flex-col items-end gap-1">
                    <span className="text-base font-semibold tabular-nums">
                      {p.score.toFixed(0)}
                    </span>
                    <span className="text-xs text-muted-foreground">
                      conf {pct(p.confidence)}
                    </span>
                    <RobustnessBadge mc={p.mc} />
                  </ItemActions>
                </Button>
              </Item>
            ))}
          </ItemGroup>
        ) : (
          <Empty>
            <EmptyHeader>
              <EmptyTitle>No candidates</EmptyTitle>
              <EmptyDescription>
                Nothing{" "}
                {filter === "all" ? "" : STATUS_LABEL[filter].toLowerCase()} in
                the queue yet.
              </EmptyDescription>
            </EmptyHeader>
          </Empty>
        )}
      </ScrollArea>
    </div>
  )
}
