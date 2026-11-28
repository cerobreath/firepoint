import { type ReactNode, useId } from "react"

import { LoadError } from "@/components/load-error"

type SensorsSectionProps = {
  title: string
  children: ReactNode
  className?: string
}

export function SensorsSection({
  title,
  children,
  className,
}: SensorsSectionProps) {
  const headingId = useId()
  return (
    <section aria-labelledby={headingId} className={className}>
      <h2
        id={headingId}
        className="text-[17px] leading-[21px] font-bold text-text-1"
      >
        {title}
      </h2>
      {children}
    </section>
  )
}

export function SectionDivider() {
  return <div aria-hidden className="my-8 h-px bg-hairline" />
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
