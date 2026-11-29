import { m } from "framer-motion"
import { ChevronDown, ChevronUp } from "lucide-react"
import {
  type KeyboardEvent,
  lazy,
  type ReactNode,
  Suspense,
  useRef,
  useState,
} from "react"

import { Button } from "@/components/ui/button"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { KEYMAP } from "@/lib/keymap"
import { dispatch } from "@/lib/keys"
import { cn } from "@/lib/utils"
import type { Candidate, ReviewStatus } from "@/types/api"
import { formatUtcDayTime } from "@/utils/format-time"
import {
  type GroundCrop,
  groundCropImage,
  groundCropsNewestFirst,
} from "@/utils/ground-evidence"
import { accessStateOf } from "@/utils/passability"

import {
  type ListColumn,
  type ListColumnId,
  visibleColumns,
} from "../utils/list-columns"
import { rowEnter } from "../utils/list-motion"
import type { ListSort, SensorFilter, SortKey } from "../utils/list-params"
import { SENSOR_FILTERS } from "../utils/list-params"
import {
  formatConfidence,
  formatPosition,
  formatRank,
  formatScoreRange,
  SENSOR_OF_FILTER,
  siteLabel,
} from "../utils/list-rows"

import { CropThumbnail } from "./crop-thumbnail"
import { SensorGlyph } from "./sensor-glyph"
import { AccessTag, StatusGlyph } from "./status-glyph"

const MotionTableRow = m.create(TableRow)

const ImageLightbox = lazy(() =>
  import("@/lib/image-lightbox").then((module) => ({
    default: module.ImageLightbox,
  }))
)

const SKELETON_ROWS = 8
const SKELETON_SITE_WIDTHS = [180, 120, 150, 200, 140, 170, 110, 160]

const SKELETON_BAR: Record<ListColumnId, string> = {
  rank: "ml-auto w-4",
  crop: "w-8",
  site: "",
  score: "ml-auto w-6",
  range: "ml-auto w-12",
  confidence: "ml-auto w-8",
  sensors: "w-11",
  last_observed: "ml-auto w-24",
  position: "ml-auto w-10",
  status: "w-[72px]",
}

export const STATUS_TEXT: Record<ReviewStatus, string> = {
  pending_review: "To review",
  confirmed: "Confirmed",
  rejected: "Rejected",
}

const SENSOR_NAME: Record<SensorFilter, string> = {
  radar: "Radar",
  optical: "Optical",
  thermal: "Thermal",
  ground: "Ground",
}

const ARIA_SORT = { asc: "ascending", desc: "descending" } as const

type SortableHeaderProps = {
  column: ListColumn & { sortKey: SortKey }
  sort: ListSort
  onSort: (key: SortKey) => void
}

function SortableHeader({ column, sort, onSort }: SortableHeaderProps) {
  const active = sort.key === column.sortKey
  const Chevron = sort.direction === "asc" ? ChevronUp : ChevronDown
  return (
    <Button
      variant="ghost"
      onClick={() => onSort(column.sortKey)}
      className={cn(
        "h-4 gap-2 rounded-none p-0 text-[13px] leading-4 font-normal hover:bg-transparent hover:text-text-1 dark:hover:bg-transparent",
        active ? "text-text-1" : "text-text-2"
      )}
    >
      {active && <Chevron aria-hidden className="size-3" strokeWidth={1.5} />}
      {column.label}
    </Button>
  )
}

type HeaderRowProps = {
  columns: readonly ListColumn[]
  sort: ListSort
  onSort: (key: SortKey) => void
  showFiller: boolean
}

function HeaderRow({ columns, sort, onSort, showFiller }: HeaderRowProps) {
  return (
    <TableRow className="border-0 hover:bg-transparent">
      {columns.map((column) => (
        <TableHead
          key={column.id}
          aria-sort={
            column.sortKey && sort.key === column.sortKey
              ? ARIA_SORT[sort.direction]
              : undefined
          }
          className={cn(
            "sticky top-0 z-10 h-8 border-b border-hairline bg-surface-1 py-0 pr-0 text-[13px] leading-4 font-normal text-text-2",
            column.className,
            column.align === "right" ? "text-right" : "text-left"
          )}
        >
          {column.sortKey ? (
            <SortableHeader
              column={{ ...column, sortKey: column.sortKey }}
              sort={sort}
              onSort={onSort}
            />
          ) : (
            column.label
          )}
        </TableHead>
      ))}
      {showFiller && (
        <TableHead
          aria-hidden
          className="sticky top-0 z-10 h-8 border-b border-hairline bg-surface-1 p-0"
        />
      )}
    </TableRow>
  )
}

function SensorSlots({ candidate }: { candidate: Candidate }) {
  const present = SENSOR_FILTERS.filter((filter) =>
    candidate.properties.sensors.includes(SENSOR_OF_FILTER[filter])
  )
  return (
    <span className="flex items-center gap-1">
      {SENSOR_FILTERS.map((filter) => (
        <SensorGlyph
          key={filter}
          sensor={filter}
          className={present.includes(filter) ? undefined : "invisible"}
        />
      ))}
      <span className="sr-only">
        {present.map((filter) => SENSOR_NAME[filter]).join(", ")}
      </span>
    </span>
  )
}

type CropHandlers = {
  onOpenCrops: (crops: GroundCrop[], trigger: HTMLElement) => void
  onCropExpired: (evidenceId: string) => boolean
}

function cellContent(
  id: ListColumnId,
  candidate: Candidate,
  crops: CropHandlers
): ReactNode {
  const props = candidate.properties
  switch (id) {
    case "rank":
      return formatRank(props.rank)
    case "crop": {
      const series = groundCropsNewestFirst(props.evidence)
      const [newest] = series
      return newest ? (
        <CropThumbnail
          key={newest.crop_url}
          crop={newest}
          onOpen={(trigger) => crops.onOpenCrops(series, trigger)}
          onExpired={crops.onCropExpired}
        />
      ) : null
    }
    case "site": {
      const site = siteLabel(candidate)
      const access = accessStateOf(props)
      return (
        <span className="flex min-w-0 items-center gap-2">
          <span
            className={cn(
              "block truncate",
              site.named && "text-[15px] leading-[18px] font-bold"
            )}
          >
            {site.text}
          </span>
          {access && <AccessTag state={access} />}
        </span>
      )
    }
    case "score":
      return Math.round(props.score)
    case "range":
      return formatScoreRange(candidate)
    case "confidence":
      return formatConfidence(props.confidence)
    case "sensors":
      return <SensorSlots candidate={candidate} />
    case "last_observed":
      return formatUtcDayTime(props.last_observed)
    case "position":
      return formatPosition(props.position_uncertainty_m)
    case "status":
      return (
        <span className="flex items-center gap-1.5">
          <StatusGlyph status={props.status} />
          {STATUS_TEXT[props.status]}
        </span>
      )
  }
}

const MUTED_COLUMNS: ReadonlySet<ListColumnId> = new Set(["rank", "range"])

type DetectionRowProps = {
  candidate: Candidate
  index: number
  columns: readonly ListColumn[]
  showFiller: boolean
  selected: boolean
  onSelect: (key: string) => void
  crops: CropHandlers
}

function DetectionRow({
  candidate,
  index,
  columns,
  showFiller,
  selected,
  onSelect,
  crops,
}: DetectionRowProps) {
  const selectOnKey = (event: KeyboardEvent<HTMLTableRowElement>) => {
    dispatch(event.nativeEvent, [
      { keys: KEYMAP.openRow, run: () => onSelect(candidate.id) },
    ])
  }
  return (
    <MotionTableRow
      {...rowEnter(index)}
      data-candidate-key={candidate.id}
      data-state={selected ? "selected" : undefined}
      aria-current={selected ? "true" : undefined}
      tabIndex={selected ? 0 : -1}
      onClick={() => onSelect(candidate.id)}
      onKeyDown={selectOnKey}
      className={cn(
        "h-8 cursor-pointer border-0 text-[13px] leading-4 text-text-1 tabular-nums outline-none hover:bg-surface-2 focus-visible:bg-surface-2 data-[state=selected]:bg-surface-2",
        selected && "[&>td:first-child]:before:bg-primary"
      )}
    >
      {columns.map((column) => (
        <TableCell
          key={column.id}
          className={cn(
            "relative h-8 border-b border-hairline py-0 pr-0 first:before:absolute first:before:inset-y-0 first:before:left-0 first:before:w-0.5",
            column.className,
            column.align === "right" ? "text-right" : "text-left",
            MUTED_COLUMNS.has(column.id) && "text-text-2"
          )}
        >
          {cellContent(column.id, candidate, crops)}
        </TableCell>
      ))}
      {showFiller && (
        <TableCell aria-hidden className="border-b border-hairline p-0" />
      )}
    </MotionTableRow>
  )
}

function SkeletonRows({
  columns,
  showFiller,
}: {
  columns: readonly ListColumn[]
  showFiller: boolean
}) {
  return Array.from({ length: SKELETON_ROWS }, (_, row) => (
    <TableRow
      key={row}
      data-testid="skeleton-row"
      className="h-8 border-0 hover:bg-transparent"
    >
      {columns.map((column) => (
        <TableCell
          key={column.id}
          className={cn(
            "h-8 border-b border-hairline py-0 pr-0",
            column.className
          )}
        >
          <span
            className={cn(
              "block h-2.5 rounded-xs bg-surface-2",
              SKELETON_BAR[column.id]
            )}
            style={
              column.id === "site"
                ? { width: SKELETON_SITE_WIDTHS[row] }
                : undefined
            }
          />
        </TableCell>
      ))}
      {showFiller && (
        <TableCell aria-hidden className="border-b border-hairline p-0" />
      )}
    </TableRow>
  ))
}

type DetectionsTableProps = {
  rows: readonly Candidate[]
  showStatus: boolean
  skeleton: boolean
  sort: ListSort
  onSort: (key: SortKey) => void
  selectedKey: string | null
  onSelect: (key: string) => void
  onCropExpired: (evidenceId: string) => boolean
}

type CropViewer = { crops: GroundCrop[]; index: number; open: boolean }

const cropImage = (crop: GroundCrop) =>
  groundCropImage(crop, formatUtcDayTime(crop.observed_at))

export function DetectionsTable({
  rows,
  showStatus,
  skeleton,
  sort,
  onSort,
  selectedKey,
  onSelect,
  onCropExpired,
}: DetectionsTableProps) {
  const columns = visibleColumns(showStatus)
  const showFiller = !showStatus
  const [viewer, setViewer] = useState<CropViewer | null>(null)
  const returnFocus = useRef<HTMLElement | null>(null)
  const crops: CropHandlers = {
    onOpenCrops: (series, trigger) => {
      returnFocus.current = trigger
      setViewer({ crops: series, index: 0, open: true })
    },
    onCropExpired,
  }
  return (
    <>
      <Table
        aria-label="Detections"
        className="table-fixed border-separate border-spacing-0 text-[13px]"
      >
        <TableHeader className="[&_tr]:border-0">
          <HeaderRow
            columns={columns}
            sort={sort}
            onSort={onSort}
            showFiller={showFiller}
          />
        </TableHeader>
        <TableBody>
          {skeleton ? (
            <SkeletonRows columns={columns} showFiller={showFiller} />
          ) : (
            rows.map((candidate, index) => (
              <DetectionRow
                key={candidate.id}
                candidate={candidate}
                index={index}
                columns={columns}
                showFiller={showFiller}
                selected={candidate.id === selectedKey}
                onSelect={onSelect}
                crops={crops}
              />
            ))
          )}
        </TableBody>
      </Table>
      {viewer && (
        <Suspense fallback={null}>
          <ImageLightbox
            images={viewer.crops.map(cropImage)}
            index={viewer.index}
            open={viewer.open}
            onIndexChange={(index) =>
              setViewer((current) => current && { ...current, index })
            }
            onClose={() =>
              setViewer((current) => current && { ...current, open: false })
            }
            onClosed={() => {
              setViewer(null)
              returnFocus.current?.focus()
            }}
          />
        </Suspense>
      )}
    </>
  )
}
