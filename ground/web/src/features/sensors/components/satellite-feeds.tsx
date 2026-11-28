import { Skeleton } from "@/components/ui/skeleton"
import { useFeeds } from "@/lib/api/feeds/get-feeds"
import type { Feed } from "@/types/api"

import { useDelayedFlag } from "../hooks/use-delayed-flag"
import { FEED_NAME, FEED_STATE, formatObservedAt } from "../utils/sensor-format"

import { FeedGlyph, ReadingValue } from "./sensor-glyph"
import { SectionLoadError, SensorsSection } from "./sensors-section"

export const ROW_CLASS =
  "flex h-9 items-center gap-3 border-b border-hairline/60 text-[15px] leading-[18px]"

function FeedRow({ feed }: { feed: Feed }) {
  const reading = FEED_STATE[feed.state]
  const observed = feed.last_observed_at
    ? formatObservedAt(feed.last_observed_at)
    : "None yet"
  return (
    <li aria-label={FEED_NAME[feed.sensor]} className={ROW_CLASS}>
      <FeedGlyph sensor={feed.sensor} />
      <span className="min-w-0 flex-1 truncate text-text-1">
        {FEED_NAME[feed.sensor]}
      </span>
      <span className="shrink-0 text-right">
        <ReadingValue
          reading={{ text: observed, abnormal: reading.abnormal }}
          normalClassName="text-text-1"
        />
        <span className="sr-only">, {reading.text}</span>
      </span>
    </li>
  )
}

export function SatelliteFeeds() {
  const feeds = useFeeds()
  const showSkeleton = useDelayedFlag(feeds.isPending)

  return (
    <SensorsSection
      title="Satellites"
      aside={
        <span className="text-[13px] leading-4 text-text-2">
          Last observation
        </span>
      }
    >
      {feeds.isError && !feeds.data ? (
        <SectionLoadError onRetry={() => void feeds.refetch()}>
          Feed status could not be loaded.
        </SectionLoadError>
      ) : (
        <ul aria-label="Satellite feeds">
          {feeds.data?.map((feed) => (
            <FeedRow key={feed.sensor} feed={feed} />
          ))}
          {showSkeleton && (
            <li className={ROW_CLASS}>
              <Skeleton className="h-[18px] w-full rounded-[2px] bg-surface-2" />
            </li>
          )}
        </ul>
      )}
    </SensorsSection>
  )
}
