import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { useFeeds } from "@/lib/api/feeds/get-feeds"
import type { Feed } from "@/types/api"

import { useDelayedFlag } from "../hooks/use-delayed-flag"
import { FEED_NAME, FEED_STATE, formatObservedAt } from "../utils/sensor-format"

import { FeedGlyph, StateText } from "./sensor-glyph"
import { SectionLoadError, SensorsSection } from "./sensors-section"

const HEAD_CLASS =
  "h-auto px-0 pb-2 text-[13px] leading-4 font-normal text-text-2"
const ROW_CLASS = "h-10 border-hairline hover:bg-transparent"
const CELL_CLASS = "p-0 text-[15px] leading-[18px] text-text-1"
const SKELETON_ROWS = 3

function FeedRow({ feed }: { feed: Feed }) {
  return (
    <TableRow className={ROW_CLASS}>
      <TableCell className={CELL_CLASS}>
        <span className="flex items-center gap-2">
          <FeedGlyph sensor={feed.sensor} />
          {FEED_NAME[feed.sensor]}
        </span>
      </TableCell>
      <TableCell className={CELL_CLASS}>
        {feed.last_observed_at
          ? formatObservedAt(feed.last_observed_at)
          : "None yet"}
      </TableCell>
      <TableCell className={CELL_CLASS}>
        {feed.observations_in_window}
      </TableCell>
      <TableCell className={CELL_CLASS}>
        <StateText reading={FEED_STATE[feed.state]} />
      </TableCell>
    </TableRow>
  )
}

function SkeletonRows() {
  return Array.from({ length: SKELETON_ROWS }, (_, index) => (
    <TableRow key={index} className={ROW_CLASS}>
      <TableCell colSpan={4} className="p-0">
        <Skeleton className="h-[18px] w-[480px] rounded-[2px] bg-surface-2" />
      </TableCell>
    </TableRow>
  ))
}

export function SatelliteFeeds() {
  const feeds = useFeeds()
  const showSkeleton = useDelayedFlag(feeds.isPending)

  return (
    <SensorsSection title="Satellite feeds">
      {feeds.isError && !feeds.data ? (
        <SectionLoadError onRetry={() => void feeds.refetch()}>
          Feed status could not be loaded.
        </SectionLoadError>
      ) : (
        <Table className="mt-[21px] table-fixed">
          <TableHeader className="[&_tr]:border-hairline">
            <TableRow className="border-hairline hover:bg-transparent">
              <TableHead className={`w-[280px] ${HEAD_CLASS}`}>
                Sensor
              </TableHead>
              <TableHead className={`w-[240px] ${HEAD_CLASS}`}>
                Last observation
              </TableHead>
              <TableHead className={`w-[200px] ${HEAD_CLASS}`}>
                Observations in window
              </TableHead>
              <TableHead className={HEAD_CLASS}>State</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody className="[&_tr:last-child]:border-b">
            {feeds.data?.map((feed) => (
              <FeedRow key={feed.sensor} feed={feed} />
            ))}
            {showSkeleton && <SkeletonRows />}
          </TableBody>
        </Table>
      )}
      <p className="mt-3 text-[13px] leading-4 text-text-2">
        Detections, not scenes: a quiet sky produces no observations.
      </p>
    </SensorsSection>
  )
}
