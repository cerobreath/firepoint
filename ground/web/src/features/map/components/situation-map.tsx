import type { FeatureCollection, Geometry } from "geojson"
import * as maplibregl from "maplibre-gl"
import type {
  GeoJSONSource,
  MapLayerMouseEvent,
  StyleSpecification,
} from "maplibre-gl"
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url"
import { useEffect, useRef, useState } from "react"

import { Card, CardContent } from "@/components/ui/card"
import { Label } from "@/components/ui/label"
import { Switch } from "@/components/ui/switch"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import type { CandidateCollection, Surface } from "@/types/api"
import {
  pct,
  SENSOR_LABEL,
  SENSOR_NAME,
  SENSOR_SWATCH,
  SENSOR_TOKEN,
} from "@/utils/format"
import { themeColor } from "@/utils/theme-color"

maplibregl.setWorkerUrl(workerUrl)

type Basemap = "s2" | "osm"

const BASEMAPS: Record<
  Basemap,
  { tiles: string[]; maxzoom: number; attribution: string }
> = {
  s2: {
    tiles: [
      "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2023_3857/default/g/{z}/{y}/{x}.jpg",
    ],
    maxzoom: 15,
    attribution:
      'Sentinel-2 cloudless 2023 by <a href="https://s2maps.eu">EOX</a> (contains modified Copernicus Sentinel data 2023)',
  },
  osm: {
    tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
    maxzoom: 19,
    attribution:
      '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  },
}

const BASE_PAINT = { "raster-fade-duration": 150 }

const palette = () => ({
  sensor: [
    "match",
    ["get", "sensor"],
    ...Object.entries(SENSOR_TOKEN).flatMap(([k, v]) => [k, themeColor(v)]),
    themeColor("--muted-foreground"),
  ] as unknown as string,
  surface: [
    "interpolate",
    ["linear"],
    ["get", "p"],
    ...[0.01, 0.05, 0.15, 0.35, 0.7].flatMap((stop, i) => [
      stop,
      themeColor(`--heat-${i + 1}`),
    ]),
  ] as unknown as string,
  markerFill: themeColor("--background", 0.85),
  status: [
    "match",
    ["get", "status"],
    "confirmed",
    themeColor("--chart-2"),
    "rejected",
    themeColor("--destructive"),
    themeColor("--foreground"),
  ] as unknown as string,
  selected: themeColor("--primary"),
  text: themeColor("--foreground"),
  halo: themeColor("--background"),
})

const style = (b: Basemap): StyleSpecification => ({
  version: 8,
  glyphs: "https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf",
  sources: { base: { type: "raster", tileSize: 256, ...BASEMAPS[b] } },
  layers: [{ id: "base", type: "raster", source: "base", paint: BASE_PAINT }],
})

const evidenceFc = (c: CandidateCollection | undefined): FeatureCollection => ({
  type: "FeatureCollection",
  features: (c?.features ?? []).flatMap((f) =>
    f.properties.evidence
      .filter((e) => e.geometry)
      .map((e) => ({
        type: "Feature" as const,
        geometry: e.geometry as unknown as Geometry,
        properties: { sensor: e.sensor },
      }))
  ),
})

const candidateFc = (
  c: CandidateCollection | undefined,
  selected: string | null
): FeatureCollection => ({
  type: "FeatureCollection",
  features: (c?.features ?? []).map((f) => ({
    type: "Feature" as const,
    geometry: { type: "Point" as const, coordinates: f.properties.centroid },
    properties: {
      key: f.id,
      rank: f.properties.rank,
      score: f.properties.score,
      status: f.properties.status,
      selected: f.id === selected ? 1 : 0,
    },
  })),
})

type SituationMapProps = {
  candidates: CandidateCollection | undefined
  surface: Surface | undefined
  selectedKey: string | null
  onSelect: (candidateKey: string) => void
}

export function SituationMap({
  candidates,
  surface,
  selectedKey,
  onSelect,
}: SituationMapProps) {
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<maplibregl.Map | null>(null)
  const fitted = useRef(false)
  const onSelectRef = useRef(onSelect)
  const [ready, setReady] = useState(false)
  const [basemap, setBasemap] = useState<Basemap>("s2")
  const [showSurface, setShowSurface] = useState(true)

  useEffect(() => {
    onSelectRef.current = onSelect
  }, [onSelect])

  useEffect(() => {
    if (!container.current) return
    const m = new maplibregl.Map({
      container: container.current,
      style: style("s2"),
      center: [30.68, 49.74],
      zoom: 11,
      attributionControl: { compact: true },
    })
    m.addControl(
      new maplibregl.NavigationControl({ showCompass: false }),
      "top-right"
    )
    m.addControl(
      new maplibregl.ScaleControl({ unit: "metric" }),
      "bottom-right"
    )
    map.current = m
    const popup = new maplibregl.Popup({
      closeButton: false,
      closeOnClick: false,
      offset: 8,
    })

    m.on("style.load", () => {
      const c = palette()
      const empty: FeatureCollection = {
        type: "FeatureCollection",
        features: [],
      }
      m.addSource("surface", { type: "geojson", data: empty })
      m.addSource("evidence", { type: "geojson", data: empty })
      m.addSource("candidates", { type: "geojson", data: empty })
      m.addLayer({
        id: "surface-fill",
        type: "fill",
        source: "surface",
        paint: {
          "fill-color": c.surface,
          "fill-opacity": [
            "interpolate",
            ["linear"],
            ["get", "p"],
            0.01,
            0.3,
            0.15,
            0.55,
            0.7,
            0.75,
          ],
          "fill-outline-color": c.halo,
        },
      })
      m.addLayer({
        id: "evidence-fill",
        type: "fill",
        source: "evidence",
        filter: ["!=", ["geometry-type"], "Point"],
        paint: { "fill-color": c.sensor, "fill-opacity": 0.28 },
      })
      m.addLayer({
        id: "evidence-line",
        type: "line",
        source: "evidence",
        filter: ["!=", ["geometry-type"], "Point"],
        paint: { "line-color": c.sensor, "line-width": 1 },
      })
      m.addLayer({
        id: "evidence-pt",
        type: "circle",
        source: "evidence",
        filter: ["==", ["geometry-type"], "Point"],
        paint: {
          "circle-color": c.sensor,
          "circle-radius": 4,
          "circle-stroke-color": c.halo,
          "circle-stroke-width": 1.5,
        },
      })
      m.addLayer({
        id: "candidates",
        type: "circle",
        source: "candidates",
        paint: {
          "circle-radius": [
            "interpolate",
            ["linear"],
            ["get", "score"],
            0,
            8,
            100,
            15,
          ],
          "circle-color": c.markerFill,
          "circle-stroke-color": [
            "case",
            ["==", ["get", "selected"], 1],
            c.selected,
            c.status,
          ],
          "circle-stroke-width": [
            "case",
            ["==", ["get", "selected"], 1],
            3,
            1.5,
          ],
        },
      })
      m.addLayer({
        id: "candidate-rank",
        type: "symbol",
        source: "candidates",
        layout: {
          "text-field": ["to-string", ["get", "rank"]],
          "text-font": ["Open Sans Semibold"],
          "text-size": 11,
          "text-allow-overlap": true,
        },
        paint: { "text-color": c.text },
      })
      setReady(true)
    })
    m.on("click", "candidates", (e: MapLayerMouseEvent) => {
      const key = e.features?.[0]?.properties?.key
      if (typeof key === "string") onSelectRef.current(key)
    })
    m.on(
      "mouseenter",
      "candidates",
      () => (m.getCanvas().style.cursor = "pointer")
    )
    m.on("mouseleave", "candidates", () => (m.getCanvas().style.cursor = ""))
    m.on("mousemove", "surface-fill", (e: MapLayerMouseEvent) => {
      const f = e.features?.[0]
      if (!f) return
      const per =
        typeof f.properties.per_sensor === "string"
          ? JSON.parse(f.properties.per_sensor)
          : f.properties.per_sensor
      const rows = Object.entries(per as Record<string, number>)
        .map(
          ([k, v]) =>
            `${SENSOR_LABEL[k as keyof typeof SENSOR_LABEL] ?? k} ${pct(v, 1)}`
        )
        .join(" · ")
      popup
        .setLngLat(e.lngLat)
        .setHTML(
          `<div class="font-medium">P = ${pct(Number(f.properties.p), 1)}</div><div class="text-muted-foreground">${rows}</div>`
        )
        .addTo(m)
    })
    m.on("mouseleave", "surface-fill", () => popup.remove())
    return () => {
      popup.remove()
      m.remove()
      map.current = null
    }
  }, [])

  useEffect(() => {
    const m = map.current
    if (!m || !ready) return
    ;(m.getSource("evidence") as GeoJSONSource).setData(evidenceFc(candidates))
    ;(m.getSource("candidates") as GeoJSONSource).setData(
      candidateFc(candidates, selectedKey)
    )
    if (!fitted.current && candidates?.features.length) {
      fitted.current = true
      const b = new maplibregl.LngLatBounds()
      candidates.features
        .slice(0, 20)
        .forEach((f) => b.extend(f.properties.centroid))
      m.fitBounds(b, { padding: 80, maxZoom: 14, duration: 0 })
    }
  }, [candidates, selectedKey, ready])

  useEffect(() => {
    const m = map.current
    if (!m || !ready) return
    ;(m.getSource("surface") as GeoJSONSource).setData(
      (surface ?? {
        type: "FeatureCollection",
        features: [],
      }) as unknown as FeatureCollection
    )
  }, [surface, ready])

  useEffect(() => {
    const m = map.current
    if (!m || !ready) return
    m.setLayoutProperty(
      "surface-fill",
      "visibility",
      showSurface ? "visible" : "none"
    )
  }, [showSurface, ready])

  useEffect(() => {
    const m = map.current
    if (!m || !ready) return
    const src = m.getSource("base")
    if (src) {
      m.removeLayer("base")
      m.removeSource("base")
    }
    m.addSource("base", { type: "raster", tileSize: 256, ...BASEMAPS[basemap] })
    m.addLayer(
      { id: "base", type: "raster", source: "base", paint: BASE_PAINT },
      "surface-fill"
    )
  }, [basemap, ready])

  const candidatesRef = useRef(candidates)
  useEffect(() => {
    candidatesRef.current = candidates
  }, [candidates])
  useEffect(() => {
    const m = map.current
    const f = candidatesRef.current?.features.find((x) => x.id === selectedKey)
    if (m && f)
      m.flyTo({
        center: f.properties.centroid,
        zoom: Math.max(m.getZoom(), 14),
        speed: 1.4,
      })
  }, [selectedKey])

  return (
    <div className="relative h-full min-h-80 w-full">
      <div
        ref={container}
        className="size-full"
        aria-label="Situation map"
      />
      <Card size="sm" className="absolute top-3 left-3 gap-2 py-2">
        <CardContent className="flex items-center gap-3 px-3">
          <ToggleGroup
            type="single"
            size="sm"
            variant="outline"
            value={basemap}
            onValueChange={(v) => v && setBasemap(v as Basemap)}
            aria-label="Basemap"
          >
            <ToggleGroupItem value="s2">Sentinel-2</ToggleGroupItem>
            <ToggleGroupItem value="osm">Streets</ToggleGroupItem>
          </ToggleGroup>
          <div className="flex items-center gap-2">
            <Switch
              id="surface-toggle"
              checked={showSurface}
              onCheckedChange={setShowSurface}
            />
            <Label htmlFor="surface-toggle">Probability</Label>
          </div>
        </CardContent>
      </Card>
      <Card size="sm" className="absolute bottom-8 left-3 w-64 gap-2 py-2">
        <CardContent className="flex flex-col gap-2 px-3 text-xs text-muted-foreground">
          {showSurface && (
            <div className="flex flex-col gap-1">
              <span className="text-foreground">
                P(event in cell)
                {surface?.meta.cell_area_m2
                  ? ` · cell ${(surface.meta.cell_area_m2 / 1e4).toFixed(1)} ha · H3 r${surface.meta.res}`
                  : ""}
              </span>
              <div className="h-2 rounded-full bg-[linear-gradient(90deg,var(--heat-1),var(--heat-2),var(--heat-3),var(--heat-4),var(--heat-5))]" />
              <div className="flex justify-between tabular-nums">
                <span>1%</span>
                <span>5%</span>
                <span>15%</span>
                <span>35%</span>
                <span>70%+</span>
              </div>
            </div>
          )}
          <div className="flex flex-wrap gap-x-3 gap-y-1">
            {Object.entries(SENSOR_NAME).map(([k, name]) => (
              <span key={k} className="flex items-center gap-1">
                <span
                  className={`size-2.5 rounded-sm ${SENSOR_SWATCH[k as keyof typeof SENSOR_SWATCH]}`}
                />
                {name}
              </span>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
