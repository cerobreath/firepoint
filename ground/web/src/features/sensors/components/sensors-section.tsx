import { type ReactNode, useId } from "react"

import { cn } from "@/lib/utils"

import { LoadError } from "./load-error"

type SensorsSectionProps = {
  title: string
  aside?: ReactNode
  children: ReactNode
  className?: string
}

export function SensorsSection({
  title,
  aside,
  children,
  className,
}: SensorsSectionProps) {
  const headingId = useId()
  return (
    <section
      aria-labelledby={headingId}
      className={cn("flex flex-col", className)}
    >
      <div className="flex h-12 shrink-0 items-center justify-between gap-4">
        <h2
          id={headingId}
          className="text-[15px] leading-[18px] font-bold text-text-1"
        >
          {title}
        </h2>
        {aside}
      </div>
      {children}
    </section>
  )
}

export function SectionMessage({ children }: { children: ReactNode }) {
  return (
    <p className="py-3 text-[15px] leading-[18px] text-text-2">{children}</p>
  )
}

export function SectionLoadError({
  children,
  onRetry,
}: {
  children: ReactNode
  onRetry: () => void
}) {
  return (
    <LoadError onRetry={onRetry} className="flex-row items-center gap-4 py-3">
      {children}
    </LoadError>
  )
}
