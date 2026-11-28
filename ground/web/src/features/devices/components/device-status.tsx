import { Badge } from "@/components/ui/badge"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { useDevices } from "@/lib/api/devices/get-devices"
import { timeAgo } from "@/utils/format"

const health = (
  lastSeen: string | null,
  revoked: string | null,
  now: number
) => {
  if (revoked) return { label: "revoked", variant: "destructive" as const }
  if (!lastSeen) return { label: "never reported", variant: "outline" as const }
  const age = (now - new Date(lastSeen).getTime()) / 1000
  if (age < 120) return { label: "alerting", variant: "secondary" as const }
  return {
    label: `last alert ${timeAgo(lastSeen, now)}`,
    variant: "outline" as const,
  }
}

export function DeviceStatus() {
  const devices = useDevices()
  if (!devices.data?.length) return null
  const now = devices.dataUpdatedAt
  return (
    <div className="flex items-center gap-2" aria-label="Edge nodes">
      {devices.data.map((d) => {
        const h = health(d.last_seen_at, d.revoked_at, now)
        return (
          <Tooltip key={d.device_id}>
            <TooltipTrigger asChild>
              <Badge variant={h.variant} tabIndex={0}>
                {d.device_id} · {h.label}
              </Badge>
            </TooltipTrigger>
            <TooltipContent>
              {d.label ?? d.device_id}: last seen {timeAgo(d.last_seen_at, now)}{" "}
              · {d.evidence_24h} alerts / 24 h
            </TooltipContent>
          </Tooltip>
        )
      })}
    </div>
  )
}
