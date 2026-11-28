import { Search } from "lucide-react"

import { Input } from "@/components/ui/input"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { KEYMAP } from "@/lib/keymap"
import { matchesAny } from "@/lib/keys"

import {
  ACTION_LABEL,
  AUDIT_ACTIONS,
  type AuditAction,
  parseActions,
} from "../utils/audit-entries"

export const AUDIT_SEARCH_LABEL = "Search operator, detection or reason"

type AuditToolbarProps = {
  search: string
  actions: readonly AuditAction[]
  onSearchChange: (search: string) => void
  onActionsChange: (actions: AuditAction[]) => void
}

export function AuditToolbar({
  search,
  actions,
  onSearchChange,
  onActionsChange,
}: AuditToolbarProps) {
  return (
    <div className="flex h-12 shrink-0 items-center gap-4 border-b border-hairline bg-surface-1 px-4">
      <search className="flex h-8 w-[360px] shrink-0 items-center gap-2 rounded-xs border border-hairline bg-surface-2 pr-2 pl-2.5 focus-within:border-hairline-strong">
        <Search aria-hidden className="size-3.5 shrink-0 text-text-2" />
        <Input
          type="search"
          value={search}
          onChange={(event) => onSearchChange(event.target.value)}
          onKeyDown={(event) => {
            if (matchesAny(event.nativeEvent, KEYMAP.leaveField))
              event.currentTarget.blur()
          }}
          aria-label={AUDIT_SEARCH_LABEL}
          placeholder={AUDIT_SEARCH_LABEL}
          className="h-full rounded-none border-0 bg-transparent px-0 text-[14px] leading-[18px] text-text-1 placeholder:text-text-2 focus-visible:ring-0 md:text-[14px] dark:bg-transparent [&::-webkit-search-cancel-button]:hidden"
        />
      </search>
      <ToggleGroup
        type="multiple"
        aria-label="Actions"
        spacing={2}
        value={[...actions]}
        onValueChange={(values) =>
          onActionsChange(parseActions(values.join(",")))
        }
      >
        {AUDIT_ACTIONS.map((action) => (
          <ToggleGroupItem
            key={action}
            value={action}
            variant="outline"
            className="h-8 rounded-xs border-hairline px-3 text-[14px] leading-[18px] font-normal text-text-2 hover:bg-surface-2 hover:text-text-1 data-[state=on]:border-hairline-strong data-[state=on]:bg-surface-3 data-[state=on]:text-text-1"
          >
            {ACTION_LABEL[action]}
          </ToggleGroupItem>
        ))}
      </ToggleGroup>
    </div>
  )
}
