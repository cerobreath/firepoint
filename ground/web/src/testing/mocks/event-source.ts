import { vi } from "vitest"

export class FakeEventSource {
  static readonly CONNECTING = 0
  static readonly OPEN = 1
  static readonly CLOSED = 2
  static instances: FakeEventSource[] = []
  url: string
  readyState = FakeEventSource.CONNECTING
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
    this.readyState = FakeEventSource.OPEN
    this.emit("hello", { version: "test" })
  }

  fail({ closed = false }: { closed?: boolean } = {}) {
    this.readyState = closed
      ? FakeEventSource.CLOSED
      : FakeEventSource.CONNECTING
    this.onerror?.()
  }

  close() {
    this.closed = true
    this.readyState = FakeEventSource.CLOSED
  }
}

export function installFakeEventSource() {
  FakeEventSource.instances = []
  vi.stubGlobal("EventSource", FakeEventSource)
  return FakeEventSource
}
