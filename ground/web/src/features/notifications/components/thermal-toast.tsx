import { Button } from "@/components/ui/button"

import type { ThermalNotice } from "../stores/notification-center"
import { formatClockMinutes, hitsLabel } from "../utils/notification-format"

type ThermalToastProps = {
  notice: ThermalNotice
  onShow: () => void
}

export function ThermalToast({ notice, onShow }: ThermalToastProps) {
  return (
    <div className="flex h-14 w-80 items-center gap-2.5 rounded-[2px] border border-hairline bg-surface-2 px-3.5 font-sans text-text-1">
      <svg
        aria-hidden
        viewBox="0 0 12 12"
        className="size-3 shrink-0 text-text-2"
      >
        <path d="M6 1.5v9M1.5 6h9" stroke="currentColor" strokeWidth="1.5" />
      </svg>
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="text-[15px] leading-[18px]">Thermal anomaly</span>
        <span className="truncate text-[13px] leading-4 text-text-2">
          {notice.device} · {hitsLabel(notice.count)} ·{" "}
          {formatClockMinutes(notice.at)}
        </span>
      </div>
      <Button
        variant="ghost"
        onClick={onShow}
        className="h-6 rounded-[2px] px-0 text-[15px] leading-[18px] font-bold text-primary hover:bg-transparent hover:text-primary hover:underline dark:hover:bg-transparent"
      >
        Show
      </Button>
    </div>
  )
}
