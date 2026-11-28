import { describe, expect, it, vi } from "vitest"

import { KEYMAP } from "../keymap"
import {
  dispatch,
  type KeyPress,
  keysLabel,
  matchesAny,
  ownsKeys,
} from "../keys"

const press = (init: Partial<KeyPress>) =>
  ({
    key: "",
    code: "",
    ctrlKey: false,
    metaKey: false,
    altKey: false,
    shiftKey: false,
    preventDefault: vi.fn(),
    ...init,
  }) as KeyPress & { preventDefault: () => void }

describe("matchesAny", () => {
  it("matches a letter by its physical key on Ukrainian and Russian layouts", () => {
    expect(matchesAny(press({ key: "с", code: "KeyC" }), KEYMAP.confirm)).toBe(
      KEYMAP.confirm
    )
    expect(matchesAny(press({ key: "к", code: "KeyR" }), KEYMAP.reject)).toBe(
      KEYMAP.reject
    )
    expect(matchesAny(press({ key: "г", code: "KeyU" }), KEYMAP.undo)).toBe(
      KEYMAP.undo
    )
  })

  it("does not match a Cyrillic letter on another physical key", () => {
    expect(
      matchesAny(press({ key: "с", code: "KeyS" }), KEYMAP.confirm)
    ).toBeUndefined()
  })

  it("matches the letter typed on a Latin layout whatever its position", () => {
    expect(
      matchesAny(press({ key: "c", code: "KeyJ" }), KEYMAP.confirm)
    ).toBeDefined()
    expect(
      matchesAny(press({ key: "c", code: "KeyC" }), KEYMAP.reject)
    ).toBeUndefined()
  })

  it("finds / under the slash key on a Cyrillic layout that types a full stop there", () => {
    expect(
      matchesAny(press({ key: ".", code: "Slash" }), KEYMAP.focusSearch)
    ).toBeDefined()
    expect(
      matchesAny(press({ key: ".", code: "Period" }), KEYMAP.focusSearch)
    ).toBeUndefined()
  })

  it("accepts / typed with Shift on layouts that put it on a digit", () => {
    expect(
      matchesAny(
        press({ key: "/", code: "Digit7", shiftKey: true }),
        KEYMAP.focusSearch
      )
    ).toBeDefined()
    expect(
      matchesAny(press({ key: "-", code: "Slash" }), KEYMAP.focusSearch)
    ).toBeUndefined()
  })

  it("rejects command modifiers, Alt and IME composition", () => {
    expect(
      matchesAny(
        press({ key: "c", code: "KeyC", ctrlKey: true }),
        KEYMAP.confirm
      )
    ).toBeUndefined()
    expect(
      matchesAny(
        press({ key: "c", code: "KeyC", altKey: true }),
        KEYMAP.confirm
      )
    ).toBeUndefined()
    expect(
      matchesAny(
        press({ key: "c", code: "KeyC", isComposing: true }),
        KEYMAP.confirm
      )
    ).toBeUndefined()
  })
})

describe("dispatch", () => {
  const field = () => {
    const input = document.createElement("input")
    input.type = "search"
    return input
  }

  it("runs the first matching binding and prevents the default", () => {
    const run = vi.fn()
    const event = press({ key: "ArrowDown", code: "ArrowDown" })
    expect(dispatch(event, [{ keys: KEYMAP.selectNext, run }])).toBe(true)
    expect(run).toHaveBeenCalledOnce()
    expect(event.preventDefault).toHaveBeenCalled()
  })

  it("skips bindings whose condition is false", () => {
    const run = vi.fn()
    const event = press({ key: "c", code: "KeyC" })
    expect(
      dispatch(event, [{ keys: KEYMAP.confirm, run, when: () => false }])
    ).toBe(false)
    expect(run).not.toHaveBeenCalled()
  })

  it("leaves keys to a focused text field unless the binding works while typing", () => {
    const confirm = vi.fn()
    const cancel = vi.fn()
    const bindings = [
      { keys: KEYMAP.confirm, run: confirm },
      { keys: KEYMAP.cancel, run: cancel, whileTyping: true },
    ]
    dispatch(press({ key: "c", code: "KeyC", target: field() }), bindings)
    dispatch(
      press({ key: "Escape", code: "Escape", target: field() }),
      bindings
    )
    expect(confirm).not.toHaveBeenCalled()
    expect(cancel).toHaveBeenCalledOnce()
  })

  it("leaves keys to open menus and to a region the binding ignores", () => {
    const menu = document.createElement("div")
    menu.setAttribute("role", "menu")
    const item = menu.appendChild(document.createElement("div"))
    const map = document.createElement("div")
    map.className = "maplibregl-map"
    const canvas = map.appendChild(document.createElement("canvas"))
    const run = vi.fn()
    const bindings = [
      { keys: KEYMAP.selectNext, run, ignoreInside: ".maplibregl-map" },
    ]
    dispatch(press({ key: "ArrowDown", target: item }), bindings)
    dispatch(press({ key: "ArrowDown", target: canvas }), bindings)
    expect(run).not.toHaveBeenCalled()
    expect(ownsKeys(item)).toBe(true)
  })

  it("holds a non-repeating shortcut on auto-repeat but keeps arrows repeating", () => {
    const confirm = vi.fn()
    const next = vi.fn()
    const bindings = [
      { keys: KEYMAP.confirm, run: confirm },
      { keys: KEYMAP.selectNext, run: next },
    ]
    dispatch(press({ key: "c", code: "KeyC", repeat: true }), bindings)
    dispatch(press({ key: "ArrowDown", repeat: true }), bindings)
    expect(confirm).not.toHaveBeenCalled()
    expect(next).toHaveBeenCalledOnce()
  })
})

describe("keysLabel", () => {
  it("names keys for the platform", () => {
    expect(keysLabel(KEYMAP.confirm, "windows")).toBe("C")
    expect(keysLabel(KEYMAP.focusSearch, "linux")).toBe("/")
    expect(keysLabel(KEYMAP.cancel, "windows")).toBe("Esc")
    expect(keysLabel(KEYMAP.cancel, "apple")).toBe("⎋")
  })
})
