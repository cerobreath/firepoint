import { m } from "framer-motion"
import { useCallback, useEffect, useMemo, useRef, useState } from "react"

import { LoadError } from "@/components/load-error"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import type { QueueFilter } from "@/config/paths"
import { useNow } from "@/hooks/use-now"
import { formatDecimalDegrees } from "@/utils/coordinates"

import { useDelayedFlag } from "../hooks/use-delayed-flag"
import {
  entryContains,
  navigableItems,
  type QueueEntry,
  stepSelection,
  summarize,
} from "../utils/queue-entries"
import { queueRowVariants } from "../utils/queue-motion"

import { QueueRow } from "./queue-row"

const AGE_REFRESH_MS = 60_000
const SKELETON_ROWS = 6

const EMPTY_TEXT: Record<QueueFilter, string> = {
  pending_review: "Nothing to review",
  all: "No detections",
  confirmed: "No confirmed detections",
  rejected: "No rejected detections",
}

const isTypingTarget = (target: EventTarget | null) =>
  target instanceof HTMLElement &&
  (target.isContentEditable ||
    !!target.closest(
      "input, textarea, select, [contenteditable='true'], [role='menu'], [role='listbox'], [role='dialog'], .maplibregl-map"
    ))

type QueueListProps = {
  entries: QueueEntry[]
  isLoading: boolean
  loadFailed: boolean
  onRetry: () => void
  filter: QueueFilter
  selectedKey: string | null
  onSelect: (candidateKey: string) => void
  onOpen: (candidateKey: string) => void
  query: string
  onClearQuery: () => void
}

function ColumnHeader() {
  return (
    <div className="flex h-9 shrink-0 items-center gap-2 border-b border-hairline px-4 text-[13px] leading-4 text-text-2">
      <span className="w-5 shrink-0" />
      <span className="flex-1">Site</span>
      <span className="w-16 shrink-0 text-right">Score</span>
    </div>
  )
}

function SkeletonRows() {
  return (
    <ul aria-label="Loading detections" aria-busy className="flex flex-col">
      {Array.from({ length: SKELETON_ROWS }, (_, index) => (
        <li
          key={index}
          className="flex h-[52px] flex-col justify-center gap-2 border-b border-hairline px-4"
        >
          <Skeleton className="h-3.5 w-3/5 rounded-xs bg-surface-3" />
          <Skeleton className="h-2.5 w-2/5 rounded-xs bg-surface-3" />
        </li>
      ))}
    </ul>
  )
}

export function QueueList({
  entries,
  isLoading,
  loadFailed,
  onRetry,
  filter,
  selectedKey,
  onSelect,
  onOpen,
  query,
  onClearQuery,
}: QueueListProps) {
  const now = useNow(AGE_REFRESH_MS)
  const showSkeleton = useDelayedFlag(isLoading)
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(new Set())
  const rowRefs = useRef(new Map<string, HTMLButtonElement>())
  const listRef = useRef<HTMLUListElement>(null)

  const items = useMemo(
    () => navigableItems(entries, expanded),
    [entries, expanded]
  )

  const registerRow = useCallback(
    (id: string) => (element: HTMLButtonElement | null) => {
      if (element) rowRefs.current.set(id, element)
      else rowRefs.current.delete(id)
    },
    []
  )

  const toggleGroup = (groupKey: string) =>
    setExpanded((previous) => {
      const next = new Set(previous)
      if (next.has(groupKey)) next.delete(groupKey)
      else next.add(groupKey)
      return next
    })

  useEffect(() => {
    const moveSelection = (event: KeyboardEvent) => {
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey)
        return
      if (event.defaultPrevented || isTypingTarget(event.target)) return
      const next = stepSelection(
        items,
        selectedKey,
        event.key === "ArrowDown" ? 1 : -1
      )
      if (!next) return
      event.preventDefault()
      onSelect(next.candidateKey)
      const row = rowRefs.current.get(next.id)
      row?.scrollIntoView({ block: "nearest" })
      if (listRef.current?.contains(document.activeElement)) row?.focus()
    }
    window.addEventListener("keydown", moveSelection)
    return () => window.removeEventListener("keydown", moveSelection)
  }, [items, selectedKey, onSelect])

  if (entries.length === 0) {
    if (loadFailed)
      return (
        <LoadError onRetry={onRetry} className="px-4 pt-6">
          Detections could not be loaded.
        </LoadError>
      )
    if (isLoading) return showSkeleton ? <SkeletonRows /> : null
    if (query.trim())
      return (
        <div className="flex flex-col items-start gap-3 px-4 pt-6">
          <p className="text-[15px] leading-5 text-text-2">
            No detections match these filters
          </p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={onClearQuery}
            className="rounded-xs border-hairline-strong bg-transparent text-sm font-normal text-text-1 dark:bg-transparent"
          >
            Clear filters
          </Button>
        </div>
      )
    return (
      <p className="px-4 pt-6 text-[15px] leading-5 text-text-2">
        {EMPTY_TEXT[filter]}
      </p>
    )
  }

  return (
    <>
      <ColumnHeader />
      <ul
        ref={listRef}
        aria-label="Detection queue"
        className="min-h-0 flex-1 overflow-y-auto"
      >
        {entries.map((entry, entryIndex) => {
          const summary = summarize(entry)
          if (entry.kind === "single")
            return (
              <m.li
                key={entry.key}
                custom={entryIndex}
                variants={queueRowVariants}
                initial="hidden"
                animate="visible"
              >
                <QueueRow
                  summary={summary}
                  now={now}
                  selected={entry.key === selectedKey}
                  onActivate={() => onOpen(entry.key)}
                  buttonRef={registerRow(entry.key)}
                />
              </m.li>
            )
          const isExpanded = expanded.has(entry.key)
          return (
            <m.li
              key={entry.key}
              custom={entryIndex}
              variants={queueRowVariants}
              initial="hidden"
              animate="visible"
            >
              <QueueRow
                summary={summary}
                now={now}
                grouped
                expanded={isExpanded}
                selected={!isExpanded && entryContains(entry, selectedKey)}
                onActivate={() => {
                  toggleGroup(entry.key)
                  if (!entryContains(entry, selectedKey))
                    onSelect(entry.members[0].id)
                }}
                buttonRef={registerRow(entry.key)}
              />
              {isExpanded && (
                <ul aria-label={`${entry.site} detections`}>
                  {entry.members.map((member, index) => (
                    <m.li
                      key={member.id}
                      custom={index}
                      variants={queueRowVariants}
                      initial="hidden"
                      animate="visible"
                    >
                      <QueueRow
                        summary={{
                          ...summarize({
                            kind: "single",
                            key: member.id,
                            candidate: member,
                          }),
                          title: formatDecimalDegrees(
                            ...member.properties.centroid
                          ),
                          named: false,
                        }}
                        now={now}
                        nested
                        selected={member.id === selectedKey}
                        onActivate={() => onOpen(member.id)}
                        buttonRef={registerRow(member.id)}
                      />
                    </m.li>
                  ))}
                </ul>
              )}
            </m.li>
          )
        })}
      </ul>
    </>
  )
}
