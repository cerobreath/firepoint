import { ChevronDown } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import {
  COORDINATE_FORMATS,
  type CoordinateFormat,
  isCoordinateFormat,
} from "@/utils/coordinates"

type CoordinateFormatMenuProps = {
  format: CoordinateFormat
  onFormatChange: (format: CoordinateFormat) => void
}

export function CoordinateFormatMenu({
  format,
  onFormatChange,
}: CoordinateFormatMenuProps) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          aria-label={`Cursor coordinate format: ${format}`}
          className="h-6 gap-1 rounded-[2px] border border-hairline-strong bg-transparent pr-1.5 pl-2 text-[13px] leading-4 font-normal text-text-2 hover:bg-surface-3 hover:text-text-2 aria-expanded:bg-surface-3 aria-expanded:text-text-2 dark:hover:bg-surface-3"
        >
          {format}
          <ChevronDown aria-hidden className="size-3" strokeWidth={1.5} />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="end"
        className="w-auto min-w-24 rounded-[2px] border border-hairline-strong bg-surface-2 p-0.5 shadow-none ring-0"
      >
        <DropdownMenuRadioGroup
          value={format}
          onValueChange={(value) => {
            if (isCoordinateFormat(value)) onFormatChange(value)
          }}
        >
          {COORDINATE_FORMATS.map((option) => (
            <DropdownMenuRadioItem
              key={option}
              value={option}
              className="h-7 rounded-[2px] text-[13px] text-text-1 focus:bg-surface-3 focus:text-text-1 [&_svg]:size-3"
            >
              {option}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
