import { Bell } from "lucide-react"
import { useState } from "react"

import { Button } from "@/components/ui/button"
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet"
import { useNow } from "@/hooks/use-now"
import { useCandidate } from "@/lib/api/candidates/get-candidate"
import { cn } from "@/lib/utils"

import { useNotices } from "../hooks/use-notices"
import { useOpenNotice } from "../hooks/use-open-notice"
import {
  clearNotices,
  type DetectionNotice,
  markAllRead,
  type Notice,
} from "../stores/notification-center"
import {
  detectionTitle,
  formatClockMinutes,
  formatClockSpan,
  formatNoticeAge,
  hitsLabel,
} from "../utils/notification-format"

import { PendingGlyph, StaleGlyph } from "./banner-frame"

const UNREAD_CAP = 99

function GroundGlyph() {
  return (
    <svg
      aria-hidden
      viewBox="0 0 12 12"
      className="size-3 shrink-0 text-text-2"
    >
      <path d="M6 1.5v9M1.5 6h9" stroke="currentColor" strokeWidth="1.5" />
    </svg>
  )
}

function LiveGlyph() {
  return <span aria-hidden className="size-2 shrink-0 rounded-full bg-live" />
}

function DetectionTitle({ notice }: { notice: DetectionNotice }) {
  const candidate = useCandidate({ candidateKey: notice.candidateKey })
  const properties = candidate.data?.properties
  return (
    <>
      New detection #{notice.rank}
      {properties ? ` · ${detectionTitle(properties)}` : ""}
    </>
  )
}

function noticeText(notice: Notice) {
  switch (notice.kind) {
    case "thermal": {
      const span =
        notice.count > 1
          ? formatClockSpan(notice.firstAt, notice.at)
          : formatClockMinutes(notice.at)
      return {
        glyph: <GroundGlyph />,
        title: `Thermal anomaly · ${notice.device}`,
        detail: `${hitsLabel(notice.count)} · ${span}`,
      }
    }
    case "detection":
      return {
        glyph: <PendingGlyph />,
        title: <DetectionTitle notice={notice} />,
        detail: `Ranked in the top three · ${formatClockMinutes(notice.at)}`,
      }
    case "connection-lost":
      return {
        glyph: <StaleGlyph />,
        title: "Connection to the ground station lost",
        detail: formatClockMinutes(notice.at),
      }
    case "connection-restored":
      return {
        glyph: <LiveGlyph />,
        title: "Connection restored",
        detail: formatClockMinutes(notice.at),
      }
  }
}

function NoticeRow({
  notice,
  now,
  onOpen,
}: {
  notice: Notice
  now: number
  onOpen: (notice: Notice) => void
}) {
  const { glyph, title, detail } = noticeText(notice)
  return (
    <li>
      <Button
        variant="ghost"
        onClick={() => onOpen(notice)}
        className={cn(
          "h-auto w-full items-start justify-start gap-3 rounded-none border-b border-hairline/60 px-4 py-3 text-left font-normal whitespace-normal hover:bg-surface-2 dark:hover:bg-surface-2",
          !notice.read && "bg-surface-2/60"
        )}
      >
        <span className="flex h-[18px] w-3 shrink-0 items-center">{glyph}</span>
        <span className="flex min-w-0 flex-1 flex-col gap-1">
          <span
            className={cn(
              "text-[15px] leading-[18px] text-text-1",
              !notice.read && "font-bold"
            )}
          >
            {title}
          </span>
          <span className="text-[13px] leading-4 text-text-2">{detail}</span>
        </span>
        <span className="flex shrink-0 flex-col items-end gap-1.5">
          <span className="text-[12px] leading-4 text-text-2">
            {formatNoticeAge(notice.at, now)}
          </span>
          {!notice.read && (
            <span
              aria-label="Unread"
              className="size-2 rounded-full bg-status-pending"
            />
          )}
        </span>
      </Button>
    </li>
  )
}

export function NotificationCenter() {
  const { notices, unread } = useNotices()
  const [open, setOpen] = useState(false)
  const now = useNow(30_000)
  const openNotice = useOpenNotice()

  const changeOpen = (next: boolean) => {
    if (!next) markAllRead()
    setOpen(next)
  }

  const label = unread > 0 ? `Notifications, ${unread} unread` : "Notifications"

  return (
    <Sheet open={open} onOpenChange={changeOpen}>
      <SheetTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          aria-label={label}
          className="relative size-8 shrink-0 rounded-[2px] text-text-2 hover:bg-surface-3 hover:text-text-1 dark:hover:bg-surface-3 pointer-coarse:size-[var(--touch-target)]"
        >
          <Bell className="size-4" strokeWidth={1.5} />
          {unread > 0 && (
            <span
              aria-hidden
              className="absolute -top-0.5 -right-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-status-pending px-1 text-[11px] leading-none font-bold text-accent-ink"
            >
              {unread > UNREAD_CAP ? `${UNREAD_CAP}+` : unread}
            </span>
          )}
        </Button>
      </SheetTrigger>
      <SheetContent
        side="right"
        className="w-full gap-0 border-hairline bg-surface-1 p-0 sm:max-w-[26rem]"
      >
        <SheetHeader className="flex-row items-center justify-between gap-4 border-b border-hairline px-4 py-3 pr-12">
          <div className="flex flex-col gap-0.5">
            <SheetTitle className="text-[17px] leading-[22px] font-bold text-text-1">
              Notifications
            </SheetTitle>
            <SheetDescription className="text-[13px] leading-4 text-text-2">
              {unread > 0 ? `${unread} unread` : "All read"} · last 24 h
            </SheetDescription>
          </div>
          {notices.length > 0 && (
            <Button
              variant="ghost"
              onClick={() => clearNotices()}
              className="h-8 rounded-[2px] px-2 text-[13px] leading-4 text-text-2 hover:bg-surface-3 hover:text-text-1 dark:hover:bg-surface-3"
            >
              Clear
            </Button>
          )}
        </SheetHeader>
        {notices.length === 0 ? (
          <p className="px-4 py-6 text-[15px] leading-[18px] text-text-2">
            Nothing in the last 24 hours.
          </p>
        ) : (
          <ul
            aria-label="Notification history"
            className="min-h-0 flex-1 overflow-y-auto"
          >
            {notices.map((notice) => (
              <NoticeRow
                key={notice.id}
                notice={notice}
                now={now}
                onOpen={(item) => {
                  changeOpen(false)
                  openNotice(item)
                }}
              />
            ))}
          </ul>
        )}
      </SheetContent>
    </Sheet>
  )
}
