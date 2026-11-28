import { ChevronDown, Monitor, Moon, Sun } from "lucide-react"
import { useId } from "react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { type ThemePreference, useAppTheme } from "@/hooks/use-app-theme"
import { useWhoami } from "@/lib/api/auth/get-whoami"
import { cn } from "@/lib/utils"

import { useLeaveSession } from "../hooks/use-leave-session"
import { monogramOf, roleLabelOf } from "../utils/monogram"

const THEMES: { value: ThemePreference; label: string; Icon: typeof Sun }[] = [
  { value: "day", label: "Day", Icon: Sun },
  { value: "night", label: "Night", Icon: Moon },
  { value: "system", label: "System", Icon: Monitor },
]

const isThemePreference = (value: string): value is ThemePreference =>
  THEMES.some((theme) => theme.value === value)

const MENU_ITEM =
  "h-9 rounded-none px-4 py-0 text-[15px] text-text-1 focus:bg-surface-3"

type AccountMenuProps = {
  organization?: string | null
  nameClassName?: string
}

export function AccountMenu({
  organization = null,
  nameClassName,
}: AccountMenuProps) {
  const whoami = useWhoami()
  const { preference, setTheme } = useAppTheme()
  const { leave, switchAccount, pending } = useLeaveSession()
  const themeLabelId = useId()

  if (!whoami.data) return null
  const { name, can_review: canReview } = whoami.data

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          aria-label={`Account: ${name}`}
          className="h-[33px] gap-2 rounded-xs px-0 font-normal hover:bg-transparent aria-expanded:bg-transparent dark:hover:bg-transparent"
        >
          <span className="flex size-7 items-center justify-center rounded-xs bg-surface-3 text-xs text-text-1">
            {monogramOf(name)}
          </span>
          <span className={cn("flex flex-col items-start", nameClassName)}>
            <span className="max-w-40 truncate text-sm leading-[17px] text-text-1">
              {name}
            </span>
            {organization && (
              <span className="text-[13px] leading-4 text-text-2">
                {organization}
              </span>
            )}
          </span>
          <ChevronDown aria-hidden className="size-3 text-text-2" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="end"
        sideOffset={8}
        className="w-[280px] rounded-xs border border-hairline-strong bg-surface-2 px-0 py-1 shadow-none ring-0"
      >
        <DropdownMenuLabel className="flex flex-col gap-0.5 px-4 pt-2.5 pb-3 font-normal">
          <span className="text-[15px] text-text-1">{name}</span>
          <span className="text-[13px] text-text-2">
            {roleLabelOf(canReview)}
          </span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator className="mx-0 my-0 bg-hairline" />
        <div className="flex h-11 items-center justify-between px-4">
          <span id={themeLabelId} className="text-[15px] text-text-1">
            Theme
          </span>
          <ToggleGroup
            type="single"
            value={preference}
            onValueChange={(value) =>
              isThemePreference(value) && setTheme(value)
            }
            aria-labelledby={themeLabelId}
            spacing={0}
            className="h-7 gap-0.5 rounded-xs border border-hairline p-0.5"
          >
            {THEMES.map(({ value, label, Icon }) => (
              <ToggleGroupItem
                key={value}
                value={value}
                className="h-6 min-w-0 gap-[5px] rounded-xs pr-1.5 pl-[5px] text-[13px] font-normal text-text-2 hover:bg-surface-3 data-[state=on]:bg-surface-3 data-[state=on]:text-text-1"
              >
                <Icon aria-hidden className="size-3" />
                {label}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
        </div>
        <DropdownMenuSeparator className="mx-0 my-0 bg-hairline" />
        <DropdownMenuItem
          className={MENU_ITEM}
          disabled={pending}
          onSelect={() => void switchAccount()}
        >
          Switch account
        </DropdownMenuItem>
        <DropdownMenuItem
          className={MENU_ITEM}
          disabled={pending}
          onSelect={leave}
        >
          Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
