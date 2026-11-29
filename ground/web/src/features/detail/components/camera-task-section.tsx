import { useId } from "react"

import type { CandidateDetailProperties } from "@/types/api"

import {
  cameraProgress,
  indicationLine,
  roadCameraTask,
  roadHeading,
} from "../utils/camera-task"
import { formatPosition } from "../utils/coordinates"
import { formatReviewTime } from "../utils/review-status"

export const UNVERIFIED_TEXT =
  "Satellite indication, not verified. Point the thermal camera here, then confirm or reject."

type CameraTaskSectionProps = {
  candidate: CandidateDetailProperties
  now: number
}

export function CameraTaskSection({ candidate, now }: CameraTaskSectionProps) {
  const titleId = useId()
  const task = roadCameraTask(candidate.evidence)
  if (!task) return null
  const progress = cameraProgress(candidate.evidence)
  return (
    <section
      aria-labelledby={titleId}
      className="flex flex-col gap-3 border-b border-hairline px-4 pt-3 pb-4"
    >
      <h3
        id={titleId}
        className="text-[15px] leading-[21px] font-bold text-text-1"
      >
        Camera task
      </h3>
      <div className="flex flex-col gap-0.5">
        <p className="text-sm leading-[19px] text-text-1">
          {indicationLine(task)}
        </p>
        {task.sites.length > 0 && (
          <p className="text-[13px] leading-[18px] text-text-2">
            Access route to {task.sites.join(", ")}
          </p>
        )}
      </div>
      <p className="text-sm leading-[19px] text-text-1">
        Look at {formatPosition(task.look_at, "DD")} ·{" "}
        {roadHeading(task.road_bearing_deg)} ·{" "}
        {Math.round(task.corridor_length_m)} m of road
      </p>
      {task.check_for.length > 0 && (
        <ul className="flex list-disc flex-col gap-0.5 pl-5 text-[13px] leading-[18px] text-text-2">
          {task.check_for.map((item) => (
            <li key={item}>{item}</li>
          ))}
          {task.fire_nearby && <li>fire reported nearby by satellite</li>}
        </ul>
      )}
      <p className="text-[13px] leading-[18px] text-text-2">
        {progress.state === "observed"
          ? `Camera observed this spot ${progress.count}× · last ${formatReviewTime(progress.last, now)}`
          : "Waiting for the camera"}
      </p>
      <p className="text-[13px] leading-[18px] text-text-2">
        {UNVERIFIED_TEXT}
      </p>
    </section>
  )
}
