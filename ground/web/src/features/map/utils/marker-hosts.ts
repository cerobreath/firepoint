import * as maplibregl from "maplibre-gl"

type Placement = {
  key: string
  lngLat: [number, number]
  raised: boolean
}

type Host = {
  element: HTMLDivElement
  marker: maplibregl.Marker | null
  map: maplibregl.Map | null
}

export class MarkerHosts {
  private hosts = new Map<string, Host>()

  elementFor(key: string): HTMLDivElement {
    const existing = this.hosts.get(key)
    if (existing) return existing.element
    const element = document.createElement("div")
    element.dataset.markerHost = key
    this.hosts.set(key, { element, marker: null, map: null })
    return element
  }

  place(map: maplibregl.Map, placements: Placement[]) {
    const wanted = new Set(placements.map(({ key }) => key))
    for (const [key, host] of this.hosts) {
      if (wanted.has(key)) continue
      host.marker?.remove()
      this.hosts.delete(key)
    }
    for (const { key, lngLat, raised } of placements) {
      this.elementFor(key)
      const host = this.hosts.get(key)
      if (!host) continue
      host.element.style.zIndex = raised ? "2" : "1"
      if (host.marker && host.map === map) {
        host.marker.setLngLat(lngLat)
        continue
      }
      host.marker?.remove()
      host.marker = new maplibregl.Marker({
        element: host.element,
        anchor: "center",
      })
        .setLngLat(lngLat)
        .addTo(map)
      host.map = map
    }
  }

  detach() {
    for (const host of this.hosts.values()) {
      host.marker?.remove()
      host.marker = null
      host.map = null
    }
  }
}
