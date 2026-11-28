import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import type { QueueFilter } from "@/config/paths"

const TABS: { filter: QueueFilter; label: string }[] = [
  { filter: "pending_review", label: "To review" },
  { filter: "all", label: "All" },
  { filter: "confirmed", label: "Confirmed" },
  { filter: "rejected", label: "Rejected" },
]

const isQueueFilter = (value: string): value is QueueFilter =>
  TABS.some((tab) => tab.filter === value)

type QueueTabsProps = {
  filter: QueueFilter
  counts: Record<QueueFilter, number>
  onFilterChange: (filter: QueueFilter) => void
}

export function QueueTabs({ filter, counts, onFilterChange }: QueueTabsProps) {
  return (
    <Tabs
      value={filter}
      onValueChange={(value) => {
        if (isQueueFilter(value)) onFilterChange(value)
      }}
      className="shrink-0 gap-0"
    >
      <TabsList
        variant="line"
        aria-label="Detection status"
        className="h-9 w-full justify-start gap-3.5 rounded-none border-b border-hairline p-0 px-4 group-data-horizontal/tabs:h-9"
      >
        {TABS.map((tab) => (
          <TabsTrigger
            key={tab.filter}
            value={tab.filter}
            className="h-full flex-none gap-1.5 rounded-none border-0 px-0 py-0 text-sm font-normal text-text-2 after:bg-primary group-data-horizontal/tabs:after:bottom-0 group-data-horizontal/tabs:after:h-px hover:text-text-1 dark:text-text-2 data-active:text-text-1 dark:data-active:border-transparent dark:data-active:text-text-1"
          >
            {tab.label}{" "}
            <span className="text-[13px] leading-[15px] tabular-nums">
              {counts[tab.filter]}
            </span>
          </TabsTrigger>
        ))}
      </TabsList>
    </Tabs>
  )
}
