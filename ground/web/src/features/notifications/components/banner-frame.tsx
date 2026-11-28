import { m } from "framer-motion"
import type { ReactNode } from "react"

import { useShouldReduceMotion } from "@/hooks/use-should-reduce-motion"
import { cn } from "@/lib/utils"

import {
  bannerContentMotion,
  bannerMotion,
} from "../utils/notifications-motion"

type BannerFrameProps = {
  label: string
  glyph: ReactNode
  bottomLineClassName: string
  children: ReactNode
  action?: ReactNode
}

export function BannerFrame({
  label,
  glyph,
  bottomLineClassName,
  children,
  action,
}: BannerFrameProps) {
  const reduceMotion = useShouldReduceMotion()
  return (
    <m.section
      aria-label={label}
      {...bannerMotion(reduceMotion)}
      className="relative shrink-0 overflow-hidden bg-surface-2"
    >
      <m.div
        {...bannerContentMotion(reduceMotion)}
        className="flex h-9 items-center justify-between pr-2.5 pl-4"
      >
        <div className="flex min-w-0 items-center gap-2 text-[15px] leading-[18px] text-text-1">
          {glyph}
          {children}
        </div>
        {action}
      </m.div>
      <div
        aria-hidden
        className={cn("absolute inset-x-0 bottom-0 h-px", bottomLineClassName)}
      />
    </m.section>
  )
}

export function PendingGlyph() {
  return (
    <svg
      aria-hidden
      viewBox="0 0 24 24"
      className="size-3 shrink-0 text-status-pending"
    >
      <path
        d="M7 7A5 5 0 1 1 17 7 5 5 0 1 1 17 17 5 5 0 1 1 7 17 5 5 0 1 1 7 7Z"
        fill="none"
        stroke="currentColor"
        strokeWidth="3"
      />
    </svg>
  )
}

export function StaleGlyph() {
  return (
    <svg aria-hidden viewBox="0 0 12 12" className="size-3 shrink-0 text-stale">
      <path d="M6 1.5 11 10.5H1Z" fill="currentColor" />
    </svg>
  )
}
