import type { CandidateDetailProperties } from "@/types/api"

const SENSOR_CONFIDENCE = /^[a-z0-9-]+: max confidence [\d.]+$/i
const NEAR_SITE = /^near \S+ '.*' at [\d.]+ m$/i
const AT_POINT_M = 1

const COUNT_WORDS = ["No", "One", "Two", "Three", "Four", "Five"]

const countWord = (count: number) => COUNT_WORDS[count] ?? String(count)

const capitalize = (text: string) =>
  text.charAt(0).toUpperCase() + text.slice(1)

const asSentence = (text: string) => {
  const trimmed = capitalize(text.trim())
  return /[.!?]$/.test(trimmed) ? trimmed : `${trimmed}.`
}

const sensorSentence = ({
  sensors,
  evidence,
}: Pick<CandidateDetailProperties, "sensors" | "evidence">) => {
  if (sensors.length > 1)
    return `${countWord(sensors.length)} sensors agree in time and place.`
  const observations = evidence.length
  return `${countWord(observations)} observation${observations === 1 ? "" : "s"} from one sensor.`
}

const siteSentence = (
  site: NonNullable<CandidateDetailProperties["nearest_site"]>
) =>
  site.distance_m < AT_POINT_M
    ? `${capitalize(site.kind)} site at the detection point.`
    : `${Math.round(site.distance_m)} m from ${site.name}.`

export type RationaleInput = Pick<
  CandidateDetailProperties,
  "rationale" | "sensors" | "evidence" | "nearest_site"
>

export function rationaleSentences(props: RationaleInput): string[] {
  const sentences: string[] = []
  let sensorsDone = false
  let siteDone = false
  for (const entry of props.rationale) {
    if (SENSOR_CONFIDENCE.test(entry.trim())) {
      if (!sensorsDone) sentences.push(sensorSentence(props))
      sensorsDone = true
      continue
    }
    if (NEAR_SITE.test(entry.trim()) && props.nearest_site) {
      if (!siteDone) sentences.push(siteSentence(props.nearest_site))
      siteDone = true
      continue
    }
    sentences.push(asSentence(entry))
  }
  return [...new Set(sentences)]
}
