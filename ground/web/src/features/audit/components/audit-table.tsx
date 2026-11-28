import { m } from "framer-motion"
import { Link } from "react-router"

import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { paths } from "@/config/paths"
import { cn } from "@/lib/utils"
import { type AuditEntry, isPassabilityEntry } from "@/types/api"
import { formatUtcDayTime } from "@/utils/format-time"

import { actionText, operatorName, parseReason } from "../utils/audit-entries"
import { freshEntry } from "../utils/audit-motion"

import { AccessGlyph, StatusGlyph } from "./status-glyph"

const MotionTableRow = m.create(TableRow)

const COLUMNS = [
  { id: "time", label: "Time (UTC)", className: "w-[176px] pl-4" },
  { id: "operator", label: "Operator", className: "w-[216px]" },
  { id: "action", label: "Action", className: "w-80" },
  { id: "detection", label: "Detection", className: "w-40" },
  { id: "reason", label: "Reason", className: "pr-4" },
] as const

export type AuditRow = {
  entry: AuditEntry
  detection: string | null
  fresh: boolean
}

function ReasonCell({ entry }: { entry: AuditEntry }) {
  const parsed = parseReason(entry)
  if (!parsed) return <span className="text-text-2">—</span>
  return (
    <span className="block truncate">
      {parsed.reason}
      {parsed.note && <span className="text-text-2"> · {parsed.note}</span>}
    </span>
  )
}

function DetectionCell({ entry, detection }: Omit<AuditRow, "fresh">) {
  return (
    <Link
      to={paths.dashboard.getHref({ candidate: entry.candidate_key })}
      aria-label={
        detection
          ? `Show detection ${detection} on the map`
          : "Show the inactive detection on the map"
      }
      className={cn(
        "text-[13px] underline-offset-2 outline-none hover:underline focus-visible:underline",
        detection ? "text-text-1" : "text-text-2"
      )}
    >
      {detection ?? "Inactive"}
    </Link>
  )
}

export function AuditTable({ rows }: { rows: readonly AuditRow[] }) {
  return (
    <Table
      aria-label="Audit log"
      className="table-fixed border-separate border-spacing-0"
    >
      <TableHeader className="[&_tr]:border-0">
        <TableRow className="border-0 hover:bg-transparent">
          {COLUMNS.map((column) => (
            <TableHead
              key={column.id}
              className={cn(
                "sticky top-0 z-10 h-8 border-b border-hairline bg-surface-1 py-0 pr-0 pl-0 text-[13px] leading-[17px] font-normal text-text-2",
                column.className
              )}
            >
              {column.label}
            </TableHead>
          ))}
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map(({ entry, detection, fresh }) => (
          <MotionTableRow
            key={entry.seq}
            {...freshEntry(fresh)}
            className="h-8 border-0 text-[14px] leading-[18px] text-text-1 hover:bg-transparent"
          >
            <TableCell className="h-8 border-b border-hairline py-0 pl-4 text-[13px] tabular-nums">
              <time dateTime={entry.at}>{formatUtcDayTime(entry.at)}</time>
            </TableCell>
            <TableCell className="h-8 truncate border-b border-hairline p-0">
              {operatorName(entry.actor)}
            </TableCell>
            <TableCell className="h-8 border-b border-hairline p-0">
              <span className="flex items-center gap-2">
                {isPassabilityEntry(entry) ? (
                  <AccessGlyph state={entry.to_status} />
                ) : (
                  <StatusGlyph status={entry.to_status} />
                )}
                {actionText(entry)}
              </span>
            </TableCell>
            <TableCell className="h-8 border-b border-hairline p-0">
              <DetectionCell entry={entry} detection={detection} />
            </TableCell>
            <TableCell className="h-8 border-b border-hairline py-0 pr-4 pl-0">
              <ReasonCell entry={entry} />
            </TableCell>
          </MotionTableRow>
        ))}
      </TableBody>
    </Table>
  )
}
