const MINUTE_S = 60
const HOUR_S = 3600
const DAY_S = 86_400
const HOURS_SHOWN_AS_HOURS = 48

export function formatAge(ageMs: number) {
  const seconds = Math.max(0, Math.floor(ageMs / 1000))
  if (seconds < MINUTE_S) return `${seconds} s`
  if (seconds < HOUR_S) return `${Math.floor(seconds / MINUTE_S)} min`
  if (seconds < HOURS_SHOWN_AS_HOURS * HOUR_S)
    return `${Math.floor(seconds / HOUR_S)} h`
  return `${Math.floor(seconds / DAY_S)} d`
}

export const ageSince = (iso: string | null | undefined, now: number) =>
  iso ? formatAge(now - new Date(iso).getTime()) : null

export const formatUtcClock = (epochMs: number) =>
  `${new Date(epochMs).toISOString().slice(11, 19)} UTC`
