import { Search } from "lucide-react"
import { useRef, useState } from "react"

import { Input } from "@/components/ui/input"
import { Kbd } from "@/components/ui/kbd"
import { useKeyBindings } from "@/hooks/use-key-bindings"
import { useSearchQuery } from "@/hooks/use-search-query"
import { KEYMAP } from "@/lib/keymap"
import { keysLabel, matchesAny } from "@/lib/keys"

import { useIsNarrowerThan } from "../hooks/use-is-narrower-than"

const SEARCH_LABEL = "Search by ID, place or MGRS"
const SHORT_PLACEHOLDER = "ID, place or MGRS"
const FULL_PLACEHOLDER_MIN_WIDTH_PX = 272

export function GlobalSearch() {
  const [query, setQuery] = useSearchQuery()
  const [draft, setDraft] = useState(query)
  const [editing, setEditing] = useState(false)
  if (!editing && query !== draft) setDraft(query)
  const input = useRef<HTMLInputElement>(null)
  const field = useRef<HTMLElement>(null)
  const narrow = useIsNarrowerThan(field, FULL_PLACEHOLDER_MIN_WIDTH_PX)

  useKeyBindings([
    { keys: KEYMAP.focusSearch, run: () => input.current?.focus() },
  ])

  return (
    <search
      ref={field}
      className="flex h-8 w-[280px] min-w-[200px] shrink items-center gap-2 rounded-xs border border-hairline bg-surface-2 pr-1.5 pl-2.5 focus-within:border-hairline-strong"
    >
      <Search aria-hidden className="size-3.5 shrink-0 text-text-2" />
      <Input
        ref={input}
        type="search"
        value={draft}
        onChange={(event) => {
          setDraft(event.target.value)
          setQuery(event.target.value)
        }}
        onFocus={() => setEditing(true)}
        onBlur={() => setEditing(false)}
        onKeyDown={(event) => {
          if (matchesAny(event.nativeEvent, KEYMAP.leaveField))
            event.currentTarget.blur()
        }}
        aria-label={SEARCH_LABEL}
        placeholder={narrow ? SHORT_PLACEHOLDER : SEARCH_LABEL}
        className="h-full rounded-none border-0 bg-transparent px-0 text-[15px] text-text-1 placeholder:text-text-2 focus-visible:ring-0 md:text-[15px] dark:bg-transparent [&::-webkit-search-cancel-button]:hidden"
      />
      <Kbd className="size-5 rounded-xs border border-hairline-strong bg-transparent text-xs font-normal text-text-2">
        {keysLabel(KEYMAP.focusSearch)}
      </Kbd>
    </search>
  )
}
