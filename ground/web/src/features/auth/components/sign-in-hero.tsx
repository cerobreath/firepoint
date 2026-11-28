import { cn } from "cn"
import { useRef, useState } from "react"

import heroImage from "@/assets/sign-in/kyiv-sentinel-2.webp"
import { Button } from "@/components/ui/button"

import { usePrefersReducedMotion } from "../hooks/use-prefers-reduced-motion"
import { canAnimate, useScenarioLoop } from "../hooks/use-scenario-loop"
import {
  HEAD_PATH,
  HEAT_FILL,
  HERO_SIZE,
  HEX_PATH,
  LATITUDES,
  LONGITUDES,
  PING_PATH,
  PINGS,
  pointsToPath,
  SWATH,
  swathTransform,
  TRACKS,
  headRestTransform,
} from "../utils/hero-scenario"

const CHALK = "#e6dcc3"
const SIGNAL = "#ffff09"

function Graticule() {
  return (
    <g>
      {LONGITUDES.map(({ x, label }) => (
        <g key={x}>
          <rect
            x={x}
            y={0}
            width={1}
            height={HERO_SIZE.height}
            fill={CHALK}
            opacity={0.1}
          />
          {label && (
            <text x={x + 4} y={24} fill={CHALK} opacity={0.55} fontSize={12}>
              {label}
            </text>
          )}
        </g>
      ))}
      {LATITUDES.map(({ y, label }) => (
        <g key={y}>
          <rect
            x={0}
            y={y}
            width={HERO_SIZE.width}
            height={1}
            fill={CHALK}
            opacity={0.1}
          />
          {label && (
            <text x={24} y={y - 2} fill={CHALK} opacity={0.55} fontSize={12}>
              {label}
            </text>
          )}
        </g>
      ))}
    </g>
  )
}

const centeredOnSelf = {
  transformBox: "fill-box",
  transformOrigin: "center",
} as const

function Scenario() {
  return (
    <g>
      <g data-anim="swath" style={{ transform: swathTransform(SWATH.fromY) }}>
        <rect
          width={SWATH.length}
          height={SWATH.band}
          fill={CHALK}
          opacity={0.1}
        />
        <rect
          y={SWATH.band}
          width={SWATH.length}
          height={1.5}
          fill={CHALK}
          opacity={0.45}
        />
      </g>
      {PINGS.map((ping) => (
        <g key={`${ping.id}-heat`} data-anim={`${ping.id}-heat`} opacity={0}>
          {ping.cells.map((cell) => (
            <path
              key={`${cell.x}-${cell.y}`}
              d={HEX_PATH}
              transform={`translate(${cell.x} ${cell.y})`}
              fill={HEAT_FILL[cell.tone].color}
              fillOpacity={HEAT_FILL[cell.tone].opacity}
            />
          ))}
        </g>
      ))}
      {TRACKS.map((track) => {
        const d = pointsToPath(track.points)
        return (
          <g key={track.id}>
            <mask id={`${track.id}-mask`} maskUnits="userSpaceOnUse">
              <path
                data-anim={`${track.id}-reveal`}
                d={d}
                pathLength={1}
                fill="none"
                stroke="#fff"
                strokeWidth={6}
                strokeDasharray="1 1"
                strokeDashoffset={1}
              />
            </mask>
            <path
              data-anim={`${track.id}-trail`}
              d={d}
              mask={`url(#${track.id}-mask)`}
              fill="none"
              stroke={CHALK}
              strokeOpacity={0.8}
              strokeWidth={1.5}
              strokeDasharray="6 6"
              strokeLinecap="round"
              strokeLinejoin="round"
              opacity={0}
            />
            <g data-anim={`${track.id}-head`} opacity={0}>
              <path
                data-anim={`${track.id}-head-path`}
                d={HEAD_PATH}
                fill="#ece6d6"
                style={{ transform: headRestTransform(track) }}
              />
            </g>
          </g>
        )
      })}
      {PINGS.map(({ id, center: [cx, cy] }) => (
        <g key={id} transform={`translate(${cx} ${cy})`}>
          <circle
            data-anim={`${id}-ring`}
            r={9}
            fill="none"
            stroke={SIGNAL}
            strokeWidth={1.5}
            opacity={0}
            style={centeredOnSelf}
          />
          <path
            data-anim={`${id}-marker`}
            d={PING_PATH}
            fill="#12110d"
            fillOpacity={0.6}
            stroke={SIGNAL}
            strokeWidth={2}
            opacity={0}
            style={centeredOnSelf}
          />
        </g>
      ))}
    </g>
  )
}

function PauseGlyph() {
  return (
    <svg viewBox="0 0 28 28" aria-hidden="true" className="size-7">
      <rect x={10} y={9} width={2} height={10} fill="currentColor" />
      <rect x={16} y={9} width={2} height={10} fill="currentColor" />
    </svg>
  )
}

function PlayGlyph() {
  return (
    <svg viewBox="0 0 28 28" aria-hidden="true" className="size-7">
      <path d="M11 8.5v11l8.5-5.5z" fill="currentColor" />
    </svg>
  )
}

export function SignInHero({ className }: { className?: string }) {
  const svg = useRef<SVGSVGElement>(null)
  const reducedMotion = usePrefersReducedMotion()
  const [paused, setPaused] = useState(false)
  const animated = !reducedMotion && canAnimate()
  useScenarioLoop(svg, { enabled: animated, paused })

  return (
    <figure
      className={cn("relative m-0 overflow-hidden bg-ops-ground", className)}
      aria-label="Satellite view of the Kyiv region"
    >
      <img
        src={heroImage}
        alt="Sentinel-2 cloudless mosaic of the Kyiv region with the Dnipro river"
        className="absolute inset-0 size-full object-cover object-left-top motion-safe:animate-in motion-safe:duration-1000 motion-safe:fade-in-0 motion-safe:fill-mode-both"
      />
      <div className="absolute inset-0 bg-ops-ground/35" />
      <svg
        ref={svg}
        aria-hidden="true"
        viewBox={`0 0 ${HERO_SIZE.width} ${HERO_SIZE.height}`}
        preserveAspectRatio="xMinYMin slice"
        className="absolute inset-0 size-full font-display"
      >
        <Graticule />
        {animated && <Scenario />}
      </svg>
      <div className="absolute inset-y-0 left-0 w-px bg-ops-line" />
      <figcaption className="absolute inset-x-6 bottom-[26px] flex h-7 items-center justify-between gap-6">
        <span className="text-[13px] leading-4 text-ops-text/80">
          Kyiv region · illustrative
        </span>
        <span className="flex min-w-0 items-center gap-3">
          <span className="truncate text-right text-xs leading-4 text-ops-text/60">
            Sentinel-2 cloudless 2023 by EOX (contains modified Copernicus
            Sentinel data 2023)
          </span>
          {animated && (
            <Button
              variant="ghost"
              size="icon"
              aria-label={paused ? "Play animation" : "Pause animation"}
              onClick={() => setPaused((p) => !p)}
              className="size-7 shrink-0 rounded-[2px] border border-ops-edge bg-ops-ground/70 p-0 text-ops-text hover:bg-ops-ground hover:text-ops-text focus-visible:border-ops-text focus-visible:ring-ops-text/40"
            >
              {paused ? <PlayGlyph /> : <PauseGlyph />}
            </Button>
          )}
        </span>
      </figcaption>
    </figure>
  )
}
