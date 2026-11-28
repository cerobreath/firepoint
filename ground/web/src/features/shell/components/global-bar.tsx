import { type ReactNode, useRef } from "react"
import { Link } from "react-router"

import { paths } from "@/config/paths"
import { cn } from "@/lib/utils"

import { useFitLevel } from "../hooks/use-fit-level"

import { DataAge } from "./data-age"
import { GlobalSearch } from "./global-search"
import { PrimaryNav } from "./primary-nav"
import { UtcClock } from "./utc-clock"

function BrandMark() {
  return (
    <svg
      aria-hidden
      viewBox="0 0 28 28"
      className="size-5 shrink-0 text-primary"
    >
      <path
        fill="currentColor"
        fillRule="evenodd"
        clipRule="evenodd"
        d="M14 19.5125L6.069 6.3105C8.46419 4.87147 11.2058 4.11123 14 4.11123C16.7942 4.11123 19.5358 4.87147 21.931 6.3105L14 19.5125ZM14 7.0875L16.625 9.7125L14 12.3375L11.375 9.7125L14 7.0875Z"
      />
      <path
        fill="currentColor"
        d="M14 23.8875C14.7732 23.8875 15.4 23.2607 15.4 22.4875C15.4 21.7143 14.7732 21.0875 14 21.0875C13.2268 21.0875 12.6 21.7143 12.6 22.4875C12.6 23.2607 13.2268 23.8875 14 23.8875Z"
      />
    </svg>
  )
}

export const BAR_FIT = { full: 0, compactAccount: 1, markOnly: 2 } as const

type GlobalBarProps = {
  account: (compact: boolean) => ReactNode
}

export function GlobalBar({ account }: GlobalBarProps) {
  const bar = useRef<HTMLElement>(null)
  const monitoring = useRef<HTMLDivElement>(null)
  const fit = useFitLevel(bar, monitoring, BAR_FIT.markOnly)
  const markOnly = fit >= BAR_FIT.markOnly
  return (
    <header
      ref={bar}
      data-fit={fit}
      className="flex h-12 shrink-0 items-center border-b border-hairline bg-surface-1 px-4 text-text-1"
    >
      <Link
        to={paths.dashboard.getHref()}
        aria-label={markOnly ? "EmergencySky" : undefined}
        className="flex shrink-0 items-center gap-2 outline-none focus-visible:underline"
      >
        <BrandMark />
        {!markOnly && (
          <span className="text-base leading-5 font-bold whitespace-nowrap">
            EmergencySky
          </span>
        )}
      </Link>
      <div className={cn("shrink-0", markOnly ? "w-4" : "w-10")} />
      <PrimaryNav />
      <div className="min-w-4 flex-1" />
      <GlobalSearch />
      <div className="min-w-4 flex-1" />
      <div className="flex shrink-0 items-center gap-5">
        <div ref={monitoring}>
          <DataAge />
        </div>
        <UtcClock />
        {account(fit >= BAR_FIT.compactAccount)}
      </div>
    </header>
  )
}
