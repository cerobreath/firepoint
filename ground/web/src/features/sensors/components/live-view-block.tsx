import { Expand } from "lucide-react"
import { Link } from "react-router"

import { Button } from "@/components/ui/button"
import { paths } from "@/config/paths"
import type { Device } from "@/types/api"

import { LivePlayer } from "./live-player"

export function LiveViewBlock({ device }: { device: Device }) {
  return (
    <div className="border-b border-hairline px-4 pt-[17px] pb-5">
      <div className="mb-2.5 flex items-center justify-between">
        <h3 className="text-[15px] leading-[18px] font-bold text-text-1">
          Live view
        </h3>
        <Button
          asChild
          variant="ghost"
          className="h-6 gap-1.5 rounded-[2px] px-0 text-[13px] leading-4 font-bold text-primary hover:bg-transparent hover:text-primary hover:underline dark:hover:bg-transparent"
        >
          <Link to={paths.camera.getHref(device.device_id)}>
            <Expand className="size-3.5" strokeWidth={1.5} />
            Open camera view
          </Link>
        </Button>
      </div>
      <LivePlayer device={device} layout="pane" />
    </div>
  )
}
