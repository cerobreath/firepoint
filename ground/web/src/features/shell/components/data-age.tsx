import { useNow } from "@/hooks/use-now"
import { useDevices } from "@/lib/api/devices/get-devices"
import { useFeeds } from "@/lib/api/feeds/get-feeds"
import { useLiveStream } from "@/lib/live-stream"
import { cn } from "@/lib/utils"

import {
  type DataAgeItem,
  feedItems,
  groundNodeItem,
  streamItem,
} from "../utils/data-age-items"

function StatusGlyph({ stale }: { stale: boolean }) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 8 8"
      className={cn("size-2 shrink-0", stale ? "text-stale" : "text-live")}
    >
      {stale ? (
        <path d="M4 1 7.33 7H.67Z" fill="currentColor" />
      ) : (
        <circle cx="4" cy="4" r="2.33" fill="currentColor" />
      )}
    </svg>
  )
}

function DataAgeEntry({ item }: { item: DataAgeItem }) {
  return (
    <li className="flex items-center gap-1 whitespace-nowrap">
      <StatusGlyph stale={item.stale} />
      <span
        className={cn(
          "text-[13px] leading-[17px]",
          item.stale ? "text-stale-label" : "text-text-2"
        )}
      >
        {item.label}
      </span>
      <span
        className={cn(
          "text-xs leading-4",
          item.stale ? "text-stale-label" : "text-text-1"
        )}
      >
        {item.value}
      </span>
      {item.stale && <span className="sr-only">, overdue</span>}
    </li>
  )
}

export function DataAge() {
  const now = useNow()
  const feeds = useFeeds()
  const devices = useDevices()
  const stream = useLiveStream()
  const items = [
    ...feedItems(feeds.data ?? [], now),
    groundNodeItem(devices.data ?? []),
    streamItem(stream, now),
  ].filter((item): item is DataAgeItem => item !== null)

  return (
    <ul aria-label="Data age" className="flex items-center gap-3">
      {items.map((item) => (
        <DataAgeEntry key={item.id} item={item} />
      ))}
    </ul>
  )
}
