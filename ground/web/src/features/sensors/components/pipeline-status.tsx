import type { ReactNode } from "react"

import { useReadiness } from "@/lib/api/health/get-readiness"
import { useStats } from "@/lib/api/stats/get-stats"
import type { Readiness } from "@/types/api"

import type { StateReading } from "../utils/sensor-format"

import { ReadingValue } from "./sensor-glyph"
import { SensorsSection } from "./sensors-section"

const PIPELINE_CHECKS = [
  { check: "postgres", label: "Database" },
  { check: "s3", label: "Storage" },
  { check: "nats", label: "Message bus" },
] as const

const UNKNOWN: StateReading = { text: "Unknown", abnormal: false }

export function readCheck(
  readiness: Readiness | undefined,
  check: string
): StateReading {
  const value = readiness?.checks[check]
  if (value === undefined) return UNKNOWN
  if (value === "ok") return { text: "OK", abnormal: false }
  if (value === "disconnected") return { text: "Disconnected", abnormal: true }
  return { text: "Error", abnormal: true }
}

function PipelineCell({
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

export function PipelineStatus() {
  const readiness = useReadiness()
  const stats = useStats()
  const checkReadings = PIPELINE_CHECKS.map(({ check, label }) => ({
    label,
    reading: readiness.isError ? UNKNOWN : readCheck(readiness.data, check),
  }))

  return (
    <SensorsSection title="Pipeline">
      <dl className="mt-[17px] grid grid-cols-[repeat(5,200px)]">
        {checkReadings.map(({ label, reading }) => (
          <PipelineCell key={label} label={label}>
            <ReadingValue reading={reading} />
          </PipelineCell>
        ))}
        <PipelineCell label="Queued events">
          {stats.data?.outbox ?? "—"}
        </PipelineCell>
        <PipelineCell label="Rejected inputs">
          {stats.data?.rejects ?? "—"}
        </PipelineCell>
      </dl>
    </SensorsSection>
  )
}
