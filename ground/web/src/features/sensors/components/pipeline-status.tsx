import { useReadiness } from "@/lib/api/health/get-readiness"
import { useStats } from "@/lib/api/stats/get-stats"
import type { Readiness } from "@/types/api"

import type { StateReading } from "../utils/sensor-format"

import { ROW_CLASS } from "./satellite-feeds"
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

export function PipelineStatus() {
  const readiness = useReadiness()
  const stats = useStats()
  const rows = [
    ...PIPELINE_CHECKS.map(({ check, label }) => ({
      label,
      reading: readiness.isError ? UNKNOWN : readCheck(readiness.data, check),
    })),
    {
      label: "Queued events",
      reading: { text: String(stats.data?.outbox ?? "—"), abnormal: false },
    },
    {
      label: "Rejected inputs",
      reading: { text: String(stats.data?.rejects ?? "—"), abnormal: false },
    },
  ]

  return (
    <SensorsSection title="Pipeline">
      <dl>
        {rows.map(({ label, reading }) => (
          <div key={label} className={ROW_CLASS}>
            <dt className="min-w-0 flex-1 truncate text-text-2">{label}</dt>
            <dd className="shrink-0 text-right text-text-1">
              <ReadingValue reading={reading} />
            </dd>
          </div>
        ))}
      </dl>
    </SensorsSection>
  )
}
