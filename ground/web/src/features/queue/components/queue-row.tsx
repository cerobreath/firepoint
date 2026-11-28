import { m } from "framer-motion"
import { ChevronDown } from "lucide-react"
import type { Ref } from "react"

import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

import {
  type EntrySummary,
  formatAgo,
  formatRange,
  formatRank,
  formatScore,
  formatUncertainty,
  showsUncertainty,
} from "../utils/queue-entries"
import { selectionTransition } from "../utils/queue-motion"

import { AccessTag, SensorGlyphs } from "./sensor-glyphs"

function SelectionBrackets() {
  return (
    <m.span
      aria-hidden
      className="pointer-events-none absolute inset-0"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      transition={selectionTransition}
    >
      <span className="absolute top-0 left-0 size-[7px] border-t-[1.5px] border-l-[1.5px] border-primary" />
      <span className="absolute top-0 right-0 size-[7px] border-t-[1.5px] border-r-[1.5px] border-primary" />
      <span className="absolute bottom-0 left-0 size-[7px] border-b-[1.5px] border-l-[1.5px] border-primary" />
      <span className="absolute right-0 bottom-0 size-[7px] border-r-[1.5px] border-b-[1.5px] border-primary" />
    </m.span>
  )
}

const metaText = (summary: EntrySummary, now: number, grouped: boolean) => {
  const age = formatAgo(summary.lastObserved, now)
  const uncertainty = showsUncertainty(summary.uncertaintyM)
    ? formatUncertainty(summary.uncertaintyM)
    : null
  if (grouped)
    return [`${summary.count} detections`, uncertainty, age]
      .filter(Boolean)
      .join(" · ")
  return [age, uncertainty].filter(Boolean).join(" · ")
}

type QueueRowProps = {
  summary: EntrySummary
  now: number
  selected: boolean
  grouped?: boolean
  expanded?: boolean
  nested?: boolean
  onActivate: () => void
  buttonRef?: Ref<HTMLButtonElement>
}

export function QueueRow({
  summary,
  now,
  selected,
  grouped = false,
  expanded = false,
  nested = false,
  onActivate,
  buttonRef,
}: QueueRowProps) {
  return (
    <Button
      ref={buttonRef}
      type="button"
      variant="ghost"
      onClick={onActivate}
      aria-current={selected ? "true" : undefined}
      aria-expanded={grouped ? expanded : undefined}
      data-selected={selected || undefined}
      className={cn(
        "relative flex h-[52px] w-full flex-col items-stretch justify-center gap-0.5 rounded-none border-0 border-b border-hairline px-4 py-0 text-left font-normal text-text-1 transition-colors duration-150 hover:bg-surface-3 hover:text-text-1 focus-visible:ring-0 focus-visible:outline-1 focus-visible:-outline-offset-1 focus-visible:outline-primary active:not-aria-[haspopup]:translate-y-0 dark:hover:bg-surface-3",
        selected && "bg-surface-2 hover:bg-surface-2 dark:hover:bg-surface-2",
        nested && "pl-7"
      )}
    >
      <span className="flex h-[21px] items-center gap-2">
        <span className="w-5 shrink-0 text-[13px] leading-4 text-text-2">
          {formatRank(summary.rank)}
        </span>
        <span className="flex min-w-0 flex-1 items-center gap-1">
          <span
            className={cn(
              "truncate",
              summary.named
                ? "text-[15px] leading-[21px] font-bold"
                : "text-[13px] leading-5"
            )}
          >
            {summary.title}
          </span>
          {grouped && (
            <ChevronDown
              aria-hidden
              className={cn(
                "size-3 shrink-0 text-text-1 transition-transform duration-150",
                expanded && "rotate-180"
              )}
            />
          )}
        </span>
        <span className="w-16 shrink-0 text-right text-lg leading-5 tabular-nums">
          {formatScore(summary.score)}
        </span>
      </span>
      <span className="flex h-[15px] items-center gap-2">
        <span className="w-5 shrink-0" />
        <span className="flex min-w-0 flex-1 items-center gap-1 text-[13px] leading-[15px] text-text-2">
          <SensorGlyphs sensors={summary.sensors} />
          {summary.access && <AccessTag state={summary.access} />}
          <span className="truncate">{metaText(summary, now, grouped)}</span>
        </span>
        <span className="w-16 shrink-0 text-right text-[13px] leading-[15px] text-text-2 tabular-nums">
          {summary.range && (
            <>
              <span className="sr-only">80% range </span>
              {formatRange(summary.range)}
            </>
          )}
        </span>
      </span>
      {selected && <SelectionBrackets />}
    </Button>
  )
}
