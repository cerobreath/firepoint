import { currentPlatform, type Platform } from "./platform"

export type KeyPress = Pick<
  KeyboardEvent,
  "key" | "code" | "ctrlKey" | "metaKey" | "altKey" | "shiftKey"
> & {
  repeat?: boolean
  isComposing?: boolean
  keyCode?: number
  defaultPrevented?: boolean
  target?: EventTarget | null
  getModifierState?: (key: string) => boolean
}

export type Shortcut = {
  key: string
  mod?: boolean
  alt?: boolean
  shift?: boolean | "either"
  repeats?: boolean
}

export type Keys = Shortcut | readonly [Shortcut, ...Shortcut[]]

export type Binding = {
  keys: Keys
  run: () => void
  when?: () => boolean
  whileTyping?: boolean
  ignoreInside?: string
}

const IME_PROCESSING = 229
const NOT_A_KEY = new Set(["Process", "Unidentified"])
const DEAD_KEY = "Dead"
const NON_ASCII_TEXT = /^\P{ASCII}+$/u
const LATIN_SCRIPT = /\p{Script=Latin}/u
const SINGLE_DIGIT = /^[0-9]$/
const SINGLE_LETTER = /^[a-z]$/
const ASCII_LETTER_OR_DIGIT = /^[a-z0-9]$/i

type SymbolPlace = { code: string; standIns: readonly string[] }

const SYMBOL_PLACES: Readonly<Partial<Record<string, SymbolPlace>>> = {
  "/": { code: "Slash", standIns: ["."] },
}

export const alternatives = (keys: Keys): readonly Shortcut[] =>
  ([] as Shortcut[]).concat(keys)

export function composing(
  e: Pick<KeyPress, "key" | "isComposing" | "keyCode">
): boolean {
  return !!e.isComposing || e.keyCode === IME_PROCESSING || NOT_A_KEY.has(e.key)
}

const altGraph = (e: KeyPress) => !!e.getModifierState?.("AltGraph")

function commandLetterByKeyCode(e: KeyPress, key: string): boolean {
  if (
    !(e.ctrlKey || e.metaKey) ||
    !SINGLE_LETTER.test(key) ||
    ASCII_LETTER_OR_DIGIT.test(e.key)
  )
    return false
  const letter = key.toUpperCase()
  return e.keyCode === letter.charCodeAt(0) && e.code === `Key${letter}`
}

function typesSymbolInPlace(e: KeyPress, key: string): boolean {
  const place = SYMBOL_PLACES[key]
  if (!place || e.code !== place.code) return false
  return place.standIns.includes(e.key) || NON_ASCII_TEXT.test(e.key)
}

function typesKey(e: KeyPress, key: string): boolean {
  if (key.length > 1) return e.key === key
  if (e.key.toLowerCase() === key) return true
  if (typesSymbolInPlace(e, key)) return true
  if (e.key === DEAD_KEY || e.key === "")
    return SINGLE_LETTER.test(key) && e.code === `Key${key.toUpperCase()}`
  if (!NON_ASCII_TEXT.test(e.key)) return commandLetterByKeyCode(e, key)
  if (SINGLE_DIGIT.test(key)) return e.code === `Digit${key}`
  if (SINGLE_LETTER.test(key))
    return e.code === `Key${key.toUpperCase()}` && !LATIN_SCRIPT.test(e.key)
  return false
}

export function commandHeld(
  e: Pick<KeyPress, "ctrlKey" | "metaKey">,
  platform: Platform = currentPlatform()
): boolean {
  return platform === "apple"
    ? e.metaKey && !e.ctrlKey
    : e.ctrlKey && !e.metaKey
}

export function matches(
  e: KeyPress,
  shortcut: Shortcut,
  platform: Platform = currentPlatform()
): boolean {
  if (
    composing(e) ||
    (platform !== "apple" && altGraph(e)) ||
    e.altKey !== !!shortcut.alt
  )
    return false
  if (shortcut.mod ? !commandHeld(e, platform) : e.ctrlKey || e.metaKey)
    return false
  if (shortcut.shift !== "either" && e.shiftKey !== !!shortcut.shift)
    return false
  return typesKey(e, shortcut.key)
}

export function matchesAny(
  e: KeyPress,
  keys: Keys,
  platform: Platform = currentPlatform()
): Shortcut | undefined {
  return alternatives(keys).find((shortcut) => matches(e, shortcut, platform))
}

const TEXT_INPUT_TYPES: ReadonlySet<string> = new Set([
  "text",
  "search",
  "url",
  "tel",
  "email",
  "password",
  "number",
  "date",
  "datetime-local",
  "month",
  "week",
  "time",
])
const KEY_OWNERS =
  '[role="dialog"], [role="alertdialog"], [role="menu"], [role="listbox"]'

type MaybeElement = {
  tagName?: string
  type?: string
  readOnly?: boolean
  isContentEditable?: boolean
  closest?: (selector: string) => unknown
}

const asElement = (target: EventTarget | null | undefined) =>
  (target as MaybeElement | null | undefined)?.tagName
    ? (target as MaybeElement)
    : null

const isTextField = (element: MaybeElement) =>
  element.tagName === "TEXTAREA" ||
  (element.tagName === "INPUT" && TEXT_INPUT_TYPES.has(element.type ?? "text"))

export function editsText(target: EventTarget | null | undefined): boolean {
  const element = asElement(target)
  if (!element) return false
  if (element.isContentEditable) return true
  return isTextField(element) && !element.readOnly
}

export function ownsKeys(target: EventTarget | null | undefined): boolean {
  const element = asElement(target)
  if (!element) return false
  if (editsText(target) || isTextField(element) || element.tagName === "SELECT")
    return true
  return !!element.closest?.(KEY_OWNERS)
}

const isInside = (target: EventTarget | null | undefined, selector: string) =>
  !!asElement(target)?.closest?.(selector)

export function dispatch(
  e: KeyPress & Pick<KeyboardEvent, "preventDefault">,
  bindings: readonly Binding[],
  platform: Platform = currentPlatform()
): boolean {
  if (e.defaultPrevented) return false
  const targetOwnsKeys = ownsKeys(e.target)
  for (const binding of bindings) {
    if (targetOwnsKeys && !binding.whileTyping) continue
    if (binding.ignoreInside && isInside(e.target, binding.ignoreInside))
      continue
    const hit = matchesAny(e, binding.keys, platform)
    if (!hit || (binding.when && !binding.when())) continue
    e.preventDefault()
    if (!e.repeat || hit.repeats) binding.run()
    return true
  }
  return false
}

const KEY_NAMES: Readonly<
  Record<"apple" | "words", Readonly<Record<string, string>>>
> = {
  apple: {
    Escape: "⎋",
    Enter: "↩",
    ArrowUp: "↑",
    ArrowDown: "↓",
    " ": "Space",
  },
  words: {
    Escape: "Esc",
    ArrowUp: "↑",
    ArrowDown: "↓",
    " ": "Space",
  },
}

export function keyName(
  key: string,
  platform: Platform = currentPlatform()
): string {
  const named = KEY_NAMES[platform === "apple" ? "apple" : "words"][key]
  return named ?? (key.length === 1 ? key.toUpperCase() : key)
}

export function shortcutLabel(
  shortcut: Shortcut,
  platform: Platform = currentPlatform()
): string {
  const key = keyName(shortcut.key, platform)
  const shift = shortcut.shift === true
  if (platform === "apple")
    return `${shortcut.alt ? "⌥" : ""}${shift ? "⇧" : ""}${shortcut.mod ? "⌘" : ""}${key}`
  return [shortcut.mod && "Ctrl", shortcut.alt && "Alt", shift && "Shift", key]
    .filter(Boolean)
    .join("+")
}

export function keysLabel(
  keys: Keys,
  platform: Platform = currentPlatform()
): string {
  return shortcutLabel(alternatives(keys)[0], platform)
}
