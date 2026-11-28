import { useEffect, useRef, useState } from "react"

import { LoadError } from "@/components/load-error"
import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { useReviews } from "@/lib/api/reviews/get-reviews"
import type { ReviewsFilters } from "@/lib/api/reviews/keys"
import type { AuditEntry } from "@/types/api"

import {
  type AuditAction,
  dedupeBySeq,
  formatDetection,
  matchesActions,
  matchesSearch,
} from "../utils/audit-entries"

import { type AuditRow, AuditTable } from "./audit-table"
import { VerifyIntegrity } from "./verify-integrity"

export const AT_TOP_TOLERANCE_PX = 4

const newEntriesText = (count: number) =>
  `${count} new ${count === 1 ? "entry" : "entries"}`

type AuditLogProps = {
  serverFilters: ReviewsFilters
  actions: readonly AuditAction[]
  search: string
  rankOf: (candidateKey: string) => number | null
  canVerify: boolean
}

export function AuditLog({
  serverFilters,
  actions,
  search,
  rankOf,
  canVerify,
}: AuditLogProps) {
  const reviews = useReviews(serverFilters)
  const area = useRef<HTMLDivElement>(null)
  const loadOlder = useRef<HTMLButtonElement>(null)
  const [atTop, setAtTop] = useState(true)
  const [watermark, setWatermark] = useState<number | null>(null)
  const [freshAbove, setFreshAbove] = useState<number | null>(null)

  const entries = dedupeBySeq(
    reviews.data?.pages.flatMap((page) => page.items) ?? []
  )
  const newestSeq = entries[0]?.seq
  const shouldRelease =
    newestSeq !== undefined &&
    (watermark === null || (atTop && newestSeq > watermark))
  if (shouldRelease) {
    setFreshAbove(watermark ?? newestSeq)
    setWatermark(newestSeq)
  }

  const detectionOf = (entry: AuditEntry) =>
    formatDetection(entry.candidate_rank ?? rankOf(entry.candidate_key))
  const visible = (entry: AuditEntry) =>
    matchesActions(entry, actions) &&
    matchesSearch(entry, search, detectionOf(entry))
  const isHeld = (entry: AuditEntry) =>
    watermark !== null && entry.seq > watermark

  const rows: AuditRow[] = entries
    .filter((entry) => !isHeld(entry) && visible(entry))
    .map((entry) => ({
      entry,
      detection: detectionOf(entry),
      fresh: freshAbove !== null && entry.seq > freshAbove,
    }))
  const heldCount = entries.filter(
    (entry) => isHeld(entry) && visible(entry)
  ).length

  useEffect(() => {
    const element = area.current
    if (!element) return
    const track = () => setAtTop(element.scrollTop <= AT_TOP_TOLERANCE_PX)
    element.addEventListener("scroll", track, { passive: true })
    return () => element.removeEventListener("scroll", track)
  }, [])

  const { hasNextPage, isFetchingNextPage, fetchNextPage } = reviews
  useEffect(() => {
    const target = loadOlder.current
    if (!target || typeof IntersectionObserver === "undefined") return
    const observer = new IntersectionObserver(
      ([visibleEntry]) => {
        if (visibleEntry?.isIntersecting && hasNextPage && !isFetchingNextPage)
          fetchNextPage()
      },
      { root: area.current }
    )
    observer.observe(target)
    return () => observer.disconnect()
  }, [hasNextPage, isFetchingNextPage, fetchNextPage])

  const showNewEntries = () => {
    area.current?.scrollTo({ top: 0 })
    setAtTop(true)
  }

  const emptyText = (() => {
    if (reviews.isPending || reviews.isError || rows.length > 0) return null
    return actions.length || search.trim()
      ? "No entries match these filters"
      : "No entries yet"
  })()

  return (
    <div className="relative min-h-0 flex-1">
      <div
        ref={area}
        data-testid="audit-scroller"
        className="h-full overflow-auto [&>[data-slot=table-container]]:overflow-visible"
      >
        <AuditTable rows={rows} />
        <div className="flex flex-col items-start gap-4 px-4 py-4">
          {reviews.isPending && (
            <span className="flex items-center gap-2 text-[13px] text-text-2">
              <Spinner className="size-3" />
              Loading entries
            </span>
          )}
          {reviews.isError && rows.length === 0 && (
            <LoadError
              onRetry={() => void reviews.refetch()}
              className="flex-row items-center gap-4 text-[14px] leading-[18px]"
            >
              The audit log could not be loaded.
            </LoadError>
          )}
          {emptyText && (
            <p className="text-[14px] leading-[18px] text-text-1">
              {emptyText}
            </p>
          )}
          {hasNextPage && (
            <Button
              ref={loadOlder}
              variant="ghost"
              disabled={isFetchingNextPage}
              onClick={() => fetchNextPage()}
              className="h-auto gap-1.5 rounded-xs p-0 text-[13px] leading-[17px] font-normal text-primary hover:bg-transparent hover:underline dark:hover:bg-transparent"
            >
              {isFetchingNextPage && <Spinner className="size-3" />}
              Load older entries
            </Button>
          )}
          <div className="flex items-center gap-6 text-[13px] leading-[17px] text-text-2">
            <p>Entries cannot be edited or deleted.</p>
            {canVerify && <VerifyIntegrity />}
          </div>
        </div>
      </div>
      {heldCount > 0 && (
        <Button
          onClick={showNewEntries}
          className="absolute top-10 left-1/2 z-20 h-7 -translate-x-1/2 rounded-xs px-3 text-[13px] font-normal"
        >
          {newEntriesText(heldCount)}
        </Button>
      )}
    </div>
  )
}
