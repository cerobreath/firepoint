import { vi } from "vitest"

export class FakeEventSource {
  static instances: FakeEventSource[] = []
  url: string
  onerror: (() => void) | null = null
  closed = false
  private listeners = new Map<string, ((event: MessageEvent) => void)[]>()

  constructor(url: string) {
    this.url = url
    FakeEventSource.instances.push(this)
  }

  static latest() {
    return FakeEventSource.instances[FakeEventSource.instances.length - 1]
  }

  addEventListener(type: string, listener: (event: MessageEvent) => void) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener])
  }

  emit(type: string, data: unknown = {}) {
    const message = new MessageEvent(type, { data: JSON.stringify(data) })
    this.listeners.get(type)?.forEach((listener) => listener(message))
  }

  open() {
    this.emit("hello", { version: "test" })
  }

  fail() {
    this.onerror?.()
  }

  close() {
    this.closed = true
  }
}

export function installFakeEventSource() {
  FakeEventSource.instances = []
  vi.stubGlobal("EventSource", FakeEventSource)
  return FakeEventSource
}
