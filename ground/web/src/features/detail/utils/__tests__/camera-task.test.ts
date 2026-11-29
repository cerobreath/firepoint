import { describe, expect, it } from "vitest"

import {
  createEvidence,
  createThermalEvidence,
} from "@/testing/data-generators"

import {
  cameraProgress,
  indicationLine,
  roadCameraTask,
  roadHeading,
} from "../camera-task"

const task = {
  task_id: "road-seg-1",
  kind: "road_check",
  road: "Street C6 (synthetic) (osm way 18)",
  look_at: [31.124716, 50.455581],
  road_bearing_deg: 2.0,
  corridor_length_m: 150,
  obstruction_likelihood: 0.59,
  indication: "likely_obstruction",
  sites: ["Aid delivery point A (demo)"],
  check_for: ["debris across the carriageway"],
  sensors: ["sentinel-1", "sentinel-2"],
  fire_nearby: false,
  priority: 0.89,
}

describe("roadCameraTask", () => {
  it("picks the road task with the highest priority, as the ground task list does", () => {
    const weaker = {
      ...task,
      task_id: "road-seg-2",
      obstruction_likelihood: 0.7,
      priority: 0.7,
    }
    const evidence = [
      createEvidence({ attrs: { camera_task: weaker } }),
      createEvidence({ attrs: { camera_task: task } }),
    ]
    expect(roadCameraTask(evidence)?.task_id).toBe("road-seg-1")
  })

  it("ignores ground evidence, site checks and malformed tasks", () => {
    expect(
      roadCameraTask([
        createThermalEvidence({ attrs: { camera_task: task } }),
        createEvidence({
          attrs: { camera_task: { ...task, kind: "site_check" } },
        }),
        createEvidence({ attrs: { camera_task: { task_id: "x" } } }),
        createEvidence({ attrs: null }),
      ])
    ).toBeNull()
  })
})

describe("task wording", () => {
  it("states the indication, road and likelihood", () => {
    expect(
      indicationLine(
        roadCameraTask([createEvidence({ attrs: { camera_task: task } })])!
      )
    ).toBe("Likely obstruction on Street C6 (synthetic) (osm way 18) (59%)")
  })

  it("turns a bearing into the axis the road runs along", () => {
    expect(roadHeading(2)).toBe("road runs N–S")
    expect(roadHeading(92)).toBe("road runs E–W")
    expect(roadHeading(313)).toBe("road runs NW–SE")
  })
})

describe("cameraProgress", () => {
  const satellite = createEvidence({ observed_at: "2026-11-27T09:20:00+00:00" })

  it("waits until the camera reports after the satellite", () => {
    const before = createThermalEvidence({
      observed_at: "2026-11-26T09:20:00+00:00",
    })
    expect(cameraProgress([satellite, before])).toEqual({ state: "waiting" })
  })

  it("counts camera reports made after the satellite saw the change", () => {
    const first = createThermalEvidence({
      observed_at: "2026-11-27T21:00:00+00:00",
    })
    const last = createThermalEvidence({
      observed_at: "2026-11-27T21:40:00+00:00",
    })
    expect(cameraProgress([satellite, last, first])).toEqual({
      state: "observed",
      count: 2,
      last: "2026-11-27T21:40:00+00:00",
    })
  })
})
