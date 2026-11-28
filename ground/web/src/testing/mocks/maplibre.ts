import { vi } from "vitest"

export const mapCalls: { method: string; args: unknown[] }[] = []

export function createMaplibreMock() {
  class FakeMap {
    handlers = new Map<string, ((...a: unknown[]) => void)[]>()
    sources = new Map<string, { setData: ReturnType<typeof vi.fn> }>()
    layers = new Set<string>()
    constructor() {
      setTimeout(() => this.handlers.get("style.load")?.forEach((h) => h()), 0)
    }
    on(event: string, a: unknown, b?: unknown) {
      const key = typeof a === "string" ? `${event}:${a}` : event
      const fn = (typeof a === "function" ? a : b) as (...x: unknown[]) => void
      this.handlers.set(key, [...(this.handlers.get(key) ?? []), fn])
      return this
    }
    fire(key: string, payload?: unknown) {
      this.handlers.get(key)?.forEach((h) => h(payload))
    }
    addControl() {
      return this
    }
    addSource(id: string) {
      this.sources.set(id, { setData: vi.fn() })
    }
    getSource(id: string) {
      return this.sources.get(id)
    }
    removeSource(id: string) {
      this.sources.delete(id)
    }
    addLayer(l: { id: string }, ...rest: unknown[]) {
      this.layers.add(l.id)
      mapCalls.push({ method: "addLayer", args: [l.id, ...rest] })
    }
    removeLayer(id: string) {
      this.layers.delete(id)
    }
    getLayer(id: string) {
      return this.layers.has(id)
    }
    setLayerZoomRange(...args: unknown[]) {
      mapCalls.push({ method: "setLayerZoomRange", args })
    }
    setLayoutProperty(...args: unknown[]) {
      mapCalls.push({ method: "setLayoutProperty", args })
    }
    getCanvas() {
      return { style: {} as Record<string, string> }
    }
    fitBounds(...args: unknown[]) {
      mapCalls.push({ method: "fitBounds", args })
    }
    flyTo(...args: unknown[]) {
      mapCalls.push({ method: "flyTo", args })
    }
    getZoom() {
      return 11
    }
    getCenter() {
      return { lng: 30.6, lat: 50.3 }
    }
    getContainer() {
      return { clientWidth: 720, clientHeight: 852 }
    }
    project([lng, lat]: [number, number]) {
      return { x: (lng - 29.8) * 600, y: (50.7 - lat) * 900 }
    }
    setSprite(...args: unknown[]) {
      mapCalls.push({ method: "setSprite", args })
    }
    setPaintProperty(...args: unknown[]) {
      mapCalls.push({ method: "setPaintProperty", args })
    }
    easeTo(...args: unknown[]) {
      mapCalls.push({ method: "easeTo", args })
    }
    zoomIn(...args: unknown[]) {
      mapCalls.push({ method: "zoomIn", args })
    }
    zoomOut(...args: unknown[]) {
      mapCalls.push({ method: "zoomOut", args })
    }
    resize() {}
    redraw() {
      return this
    }
    remove() {}
  }
  class FakeMarker {
    element: HTMLElement
    lngLat: unknown = null
    constructor({ element }: { element: HTMLElement }) {
      this.element = element
    }
    setLngLat(lngLat: unknown) {
      this.lngLat = lngLat
      return this
    }
    addTo() {
      document.body.appendChild(this.element)
      return this
    }
    remove() {
      this.element.remove()
    }
  }
  class Noop {
    setLngLat() {
      return this
    }
    setHTML() {
      return this
    }
    addTo() {
      return this
    }
    remove() {}
    extend() {
      return this
    }
  }
  return {
    setWorkerUrl: () => {},
    addProtocol: () => {},
    Map: FakeMap,
    NavigationControl: Noop,
    ScaleControl: Noop,
    Popup: Noop,
    Marker: FakeMarker,
    LngLatBounds: Noop,
  }
}
