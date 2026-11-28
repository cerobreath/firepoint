export type TimeWindow = { from: number; to: number }

export const percentAt = (at: number, { from, to }: TimeWindow) =>
  Math.min(100, Math.max(0, ((at - from) / (to - from)) * 100))

export const inWindow = (at: number, { from, to }: TimeWindow) =>
  at >= from && at <= to

const MINUTE_MS = 60_000
const DAY_MS = 86_400_000

const pad2 = (value: number) => String(value).padStart(2, "0")

const DAY_MONTH_UTC = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  timeZone: "UTC",
})

export type Tick = { at: number; label: string }

export function minuteTicks(window: TimeWindow, stepMinutes: number): Tick[] {
  const step = stepMinutes * MINUTE_MS
  const ticks: Tick[] = []
  for (let at = window.to; at >= window.from - 1; at -= step) {
    const date = new Date(at)
    ticks.unshift({
      at,
      label:
        at === window.to
          ? "now"
          : `${pad2(date.getUTCHours())}:${pad2(date.getUTCMinutes())}`,
    })
  }
  return ticks
}

export function dayTicks(window: TimeWindow): Tick[] {
  const ticks: Tick[] = []
  const firstMidnight = Math.ceil(window.from / DAY_MS) * DAY_MS
  for (let at = firstMidnight; at < window.to; at += DAY_MS)
    ticks.push({ at, label: DAY_MONTH_UTC.format(new Date(at)) })
  ticks.push({ at: window.to, label: "now" })
  return ticks
}

export function sparklinePoints(
  values: readonly { at: number; value: number }[],
  window: TimeWindow,
  range: { min: number; max: number },
  size: { width: number; height: number }
) {
  const span = range.max - range.min || 1
  return values
    .map(({ at, value }) => {
      const x = (percentAt(at, window) / 100) * size.width
      const ratio = Math.min(1, Math.max(0, (value - range.min) / span))
      const y = size.height - 1 - ratio * (size.height - 2)
      return `${x.toFixed(1)},${y.toFixed(1)}`
    })
    .join(" ")
}
