import type { ReactNode } from "react"

export function DiagnosticSpec({
  label,
  children,
}: {
  label: string
  children: ReactNode
}) {
  return (
    <div className="flex flex-col gap-1">
      <dt className="text-[13px] leading-4 text-text-2">{label}</dt>
      <dd className="text-[15px] leading-[18px] text-text-1">{children}</dd>
    </div>
  )
}
