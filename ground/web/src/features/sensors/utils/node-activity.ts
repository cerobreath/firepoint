import type { NodeSample } from "../stores/node-history"

const SAMPLE_GAP_MS = 45_000

type Segment = { from: number; to: number; up: boolean }

export function linkSegments(samples: readonly NodeSample[]): Segment[] {
  const segments: Segment[] = []
  samples.forEach((sample, index) => {
    const next = samples[index + 1]
    if (!next || next.at - sample.at > SAMPLE_GAP_MS) return
    const up = sample.online && sample.link !== "down"
    const last = segments.at(-1)
    if (last && last.up === up && last.to === sample.at) last.to = next.at
    else segments.push({ from: sample.at, to: next.at, up })
  })
  return segments
}

export function cameraMoves(samples: readonly NodeSample[]): number[] {
  return samples.flatMap((sample, index) => {
    const previous = samples[index - 1]
    if (!previous || previous.cameraMoves === null) return []
    if (sample.cameraMoves === null) return []
    return sample.cameraMoves > previous.cameraMoves ? [sample.at] : []
  })
}
