import {
  type Evidence,
  type RoadCameraTask,
  type RoadIndication,
  roadCameraTaskSchema,
} from "@/types/api"
import { isGround } from "@/utils/ground-evidence"

const INDICATION_TEXT: Record<RoadIndication, string> = {
  no_indication: "No satellite indication",
  possible_obstruction: "Possible obstruction",
  likely_obstruction: "Likely obstruction",
}

const COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"] as const

export function roadCameraTask(evidence: Evidence[]): RoadCameraTask | null {
  const tasks = evidence
    .filter((item) => !isGround(item))
    .map((item) => roadCameraTaskSchema.safeParse(item.attrs?.camera_task))
    .flatMap((parsed) => (parsed.success ? [parsed.data] : []))
  if (tasks.length === 0) return null
  return tasks.reduce((best, task) =>
    task.priority > best.priority ? task : best
  )
}

export function indicationLine(task: RoadCameraTask): string {
  const share = Math.round(task.obstruction_likelihood * 100)
  return `${INDICATION_TEXT[task.indication]} on ${task.road} (${share}%)`
}

export function roadHeading(bearingDeg: number): string {
  const normalized = ((bearingDeg % 360) + 360) % 360
  const index = Math.round(normalized / 45) % COMPASS.length
  return `road runs ${COMPASS[index]}–${COMPASS[(index + 4) % COMPASS.length]}`
}

export type CameraProgress =
  { state: "waiting" } | { state: "observed"; count: number; last: string }

export function cameraProgress(evidence: Evidence[]): CameraProgress {
  const satelliteTimes = evidence
    .filter((item) => !isGround(item))
    .map((item) => Date.parse(item.observed_at))
  const firstSatellite = Math.min(...satelliteTimes)
  const after = evidence.filter(
    (item) => isGround(item) && Date.parse(item.observed_at) >= firstSatellite
  )
  if (after.length === 0) return { state: "waiting" }
  const last = after.reduce((latest, item) =>
    Date.parse(item.observed_at) > Date.parse(latest.observed_at)
      ? item
      : latest
  )
  return { state: "observed", count: after.length, last: last.observed_at }
}
