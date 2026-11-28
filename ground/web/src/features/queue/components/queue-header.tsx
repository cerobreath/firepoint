import { ChevronDown, PanelLeftClose } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"

import {
  isQueueSort,
  QUEUE_SORT_LABEL,
  QUEUE_SORTS,
  type QueueSort,
} from "../utils/queue-entries"

type QueueHeaderProps = {
  showSort: boolean
  sort: QueueSort
  onSortChange: (sort: QueueSort) => void
  onCollapse: () => void
}

export function QueueHeader({
  showSort,
  sort,
  onSortChange,
  onCollapse,
}: QueueHeaderProps) {
  return (
    <div className="flex h-12 shrink-0 items-center gap-3 border-b border-hairline px-4">
      <h2 className="min-w-0 flex-1 text-[17px] leading-[21px] font-bold text-text-1">
        Detections
      </h2>
      {showSort && (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              type="button"
              variant="ghost"
              size="xs"
              aria-label={`Sort by ${QUEUE_SORT_LABEL[sort]}`}
              className="h-6 gap-1 rounded-xs px-1 text-sm leading-[17px] font-normal text-text-2 hover:bg-surface-3 hover:text-text-1 dark:hover:bg-surface-3"
            >
              {QUEUE_SORT_LABEL[sort]}
              <ChevronDown aria-hidden className="size-3" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="min-w-32">
            <DropdownMenuRadioGroup
              value={sort}
              onValueChange={(value) => {
                if (isQueueSort(value)) onSortChange(value)
              }}
            >
              {QUEUE_SORTS.map((option) => (
                <DropdownMenuRadioItem key={option} value={option}>
                  {QUEUE_SORT_LABEL[option]}
                </DropdownMenuRadioItem>
              ))}
            </DropdownMenuRadioGroup>
          </DropdownMenuContent>
        </DropdownMenu>
      )}
      <Button
        type="button"
        variant="outline"
        size="icon-xs"
        onClick={onCollapse}
        aria-label="Collapse detections"
        className="size-6 rounded-xs border-hairline bg-transparent text-text-2 dark:bg-transparent"
      >
        <PanelLeftClose className="size-3.5" />
      </Button>
    </div>
  )
}
