import { type ReactNode, useRef } from "react"
import { Link } from "react-router"

import { paths } from "@/config/paths"
import { cn } from "@/lib/utils"

import { useFitToWidth } from "../hooks/use-fit-to-width"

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

const NARROWEST_LEVEL = 5

export const ACCOUNT_NAME_FIT_CLASS =
  "group-data-[fit=1]/bar:hidden group-data-[fit=2]/bar:hidden group-data-[fit=3]/bar:hidden group-data-[fit=4]/bar:hidden group-data-[fit=5]/bar:hidden"
const WORDMARK_FIT_CLASS =
  "group-data-[fit=2]/bar:hidden group-data-[fit=3]/bar:hidden group-data-[fit=4]/bar:hidden group-data-[fit=5]/bar:hidden"
const BRAND_GAP_FIT_CLASS =
  "group-data-[fit=2]/bar:w-4 group-data-[fit=3]/bar:w-4 group-data-[fit=4]/bar:w-4 group-data-[fit=5]/bar:w-4"
export const SEARCH_FIT_CLASS =
  "group-data-[fit=3]/bar:hidden group-data-[fit=4]/bar:hidden group-data-[fit=5]/bar:hidden"
export const CLOCK_FIT_CLASS =
  "group-data-[fit=4]/bar:hidden group-data-[fit=5]/bar:hidden"
export const DATA_AGE_FIT_CLASS = "group-data-[fit=5]/bar:hidden"

type GlobalBarProps = {
  account: (nameClassName: string) => ReactNode
  notifications?: ReactNode
}

export function GlobalBar({ account, notifications }: GlobalBarProps) {
  const bar = useRef<HTMLElement>(null)
  const status = useRef<HTMLDivElement>(null)
  useFitToWidth(bar, status, NARROWEST_LEVEL)
  return (
    <header
      ref={bar}
      className="group/bar flex h-12 shrink-0 items-center border-b border-hairline bg-surface-1 px-4 text-text-1"
    >
      <Link
        to={paths.dashboard.getHref()}
        aria-label="EmergencySky"
        className="flex shrink-0 items-center gap-2 outline-none focus-visible:underline"
      >
        <BrandMark />
        <span
          className={cn(
            "text-base leading-5 font-bold whitespace-nowrap",
            WORDMARK_FIT_CLASS
          )}
        >
          EmergencySky
        </span>
      </Link>
      <div className={cn("w-10 shrink-0", BRAND_GAP_FIT_CLASS)} />
      <PrimaryNav />
      <div className="min-w-4 flex-1" />
      <div className={cn("flex min-w-0 shrink", SEARCH_FIT_CLASS)}>
        <GlobalSearch />
      </div>
      <div className="min-w-4 flex-1" />
      <div ref={status} className="flex shrink-0 items-center gap-5">
        <div className={DATA_AGE_FIT_CLASS}>
          <DataAge />
        </div>
        <div className={CLOCK_FIT_CLASS}>
          <UtcClock />
        </div>
        {notifications}
        {account(ACCOUNT_NAME_FIT_CLASS)}
      </div>
    </header>
  )
}
