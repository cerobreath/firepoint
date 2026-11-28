import { useNow } from "@/hooks/use-now"
import { formatUtcClock } from "@/utils/format-time"

export function UtcClock() {
  const now = useNow()
  return (
    <time
      dateTime={new Date(now).toISOString()}
      aria-label="Current time UTC"
      className="text-sm whitespace-nowrap text-text-1 tabular-nums"
    >
      {formatUtcClock(now)}
    </time>
  )
}
