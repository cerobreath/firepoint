import {
  ImageDown,
  Maximize2,
  Minimize2,
  Pause,
  Play,
  type LucideIcon,
} from "lucide-react"
import type { Ref } from "react"

import { Button } from "@/components/ui/button"
import { Kbd } from "@/components/ui/kbd"
import { KEYMAP } from "@/lib/keymap"
import { keysLabel, type Keys } from "@/lib/keys"
import { cn } from "@/lib/utils"
import type { Device } from "@/types/api"
import { formatAge, formatUtcClock } from "@/utils/format-time"

import type { LivePlayerApi, PlayerImage } from "../hooks/use-live-player"
import {
  canDecodeFramesOffscreen,
  useMjpegCanvas,
} from "../hooks/use-mjpeg-canvas"
import {
  isDimmed,
  type PlayerState,
  SOURCE_LABEL,
  stateDetail,
  stateHeadline,
} from "../utils/live-view"

import { LiveDot, StaleTriangle } from "./sensor-glyph"

const ABNORMAL: ReadonlySet<PlayerState["kind"]> = new Set([
  "stalled",
  "offline",
  "unavailable",
])

const isAbnormal = (state: PlayerState) => ABNORMAL.has(state.kind)

function StateMarker({ state }: { state: PlayerState }) {
  if (state.kind === "live") return <LiveDot />
  if (isAbnormal(state)) return <StaleTriangle />
  return null
}

const frameClassName = (dimmed: boolean) =>
  cn(
    "absolute inset-0 size-full object-contain transition-opacity duration-150 motion-reduce:transition-none",
    dimmed && "opacity-40"
  )

function StreamCanvas({
  src,
  alt,
  dimmed,
  onLoad,
  onError,
}: {
  src: string
  alt: string
  dimmed: boolean
  onLoad: () => void
  onError: () => void
}) {
  const canvasRef = useMjpegCanvas(src, {
    onFirstFrame: onLoad,
    onFailure: onError,
  })
  return (
    <>
      <canvas
        ref={canvasRef}
        aria-hidden
        data-src={src}
        className={frameClassName(dimmed)}
      />
      <span className="sr-only">{alt}</span>
    </>
  )
}

function FrameImage({
  image,
  alt,
  dimmed,
  onLoad,
  onError,
}: {
  image: PlayerImage
  alt: string
  dimmed: boolean
  onLoad: () => void
  onError: () => void
}) {
  if (image.kind === "none") return null
  const isStream = image.kind === "stream"
  if (isStream && canDecodeFramesOffscreen())
    return (
      <StreamCanvas
        key={image.src}
        src={image.src}
        alt={alt}
        dimmed={dimmed}
        onLoad={onLoad}
        onError={onError}
      />
    )
  return (
    <img
      key={image.src}
      src={image.src}
      alt={alt}
      draggable={false}
      onLoad={isStream ? onLoad : undefined}
      onError={isStream ? onError : undefined}
      className={frameClassName(dimmed)}
    />
  )
}

const HUD_PLATE =
  "absolute flex items-center gap-2 bg-surface-0/75 px-2.5 py-1.5 text-[13px] leading-4 text-text-1"

function FrameCorners() {
  return (
    <svg
      aria-hidden
      className="pointer-events-none absolute inset-3 size-[calc(100%-1.5rem)] text-ops-chalk"
      preserveAspectRatio="none"
      viewBox="0 0 100 100"
    >
      <path
        d="M0 6V0H6M94 0H100V6M100 94V100H94M6 100H0V94"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  )
}

function IntensityScale() {
  return (
    <span className={cn(HUD_PLATE, "top-6 right-6")}>
      <span
        aria-hidden
        className="h-2 w-16 bg-linear-to-r from-[#141414] to-[#f0f0f0]"
      />
      <span className="text-text-2">not °C</span>
    </span>
  )
}

const frameClock = (iso: string | null | undefined) =>
  iso ? formatUtcClock(Date.parse(iso)) : null

const formatSite = (site: NonNullable<Device["status"]>["site"]) =>
  site
    ? `${site.lat.toFixed(4)}, ${site.lon.toFixed(4)} ±${Math.round(site.uncertainty_m)} m`
    : null

function StatePlate({ state, now }: { state: PlayerState; now: number }) {
  if (state.kind === "live") return null
  const abnormal = isAbnormal(state)
  return (
    <div className="absolute inset-0 flex items-center justify-center p-6">
      <div
        className={cn(
          "flex max-w-[22rem] flex-col gap-1 rounded-[2px] border bg-surface-0/90 px-4 py-3",
          abnormal ? "border-stale" : "border-hairline-strong"
        )}
      >
        <p
          className={cn(
            "flex items-center gap-2 text-[17px] leading-[22px] font-bold",
            abnormal ? "text-stale-label" : "text-text-1"
          )}
        >
          <StateMarker state={state} />
          {stateHeadline(state)}
        </p>
        <p className="text-[13px] leading-4 text-text-2">
          {stateDetail(state, now)}
        </p>
      </div>
    </div>
  )
}

type LiveStageProps = {
  device: Device
  player: LivePlayerApi
  variant: "page" | "tile"
  stageRef?: Ref<HTMLDivElement>
  fullscreen?: boolean
  className?: string
}

export function LiveStage({
  device,
  player,
  variant,
  stageRef,
  fullscreen = false,
  className,
}: LiveStageProps) {
  const { state, image, now } = player
  const site = formatSite(device.status?.site)
  const clock = frameClock(player.frameAt)
  return (
    <div
      ref={stageRef}
      className={cn(
        "relative overflow-hidden bg-black",
        fullscreen ? "size-full" : "aspect-[5/4]",
        className
      )}
    >
      <FrameImage
        image={image}
        alt={
          image.kind === "still"
            ? `Last frame from ${device.device_id}`
            : `Live view from ${device.device_id}`
        }
        dimmed={isDimmed(state)}
        onLoad={player.onStreamLoad}
        onError={player.onStreamError}
      />
      {variant === "page" && (
        <>
          <FrameCorners />
          {clock && state.kind !== "offline" && (
            <span className={cn(HUD_PLATE, "top-6 left-6")}>{clock}</span>
          )}
          <IntensityScale />
          {site && (
            <span className={cn(HUD_PLATE, "bottom-6 left-6")}>{site}</span>
          )}
          <StatePlate state={state} now={now} />
        </>
      )}
      {variant === "tile" && <TileStateBadge state={state} now={now} />}
    </div>
  )
}

function TileStateBadge({ state, now }: { state: PlayerState; now: number }) {
  const abnormal = isAbnormal(state)
  const text =
    state.kind === "offline" && state.lastFrameAt
      ? `Offline ${formatAge(now - Date.parse(state.lastFrameAt))}`
      : state.kind === "offline"
        ? "Offline"
        : stateHeadline(state)
  return (
    <span
      className={cn(
        HUD_PLATE,
        "top-3 left-3 text-[15px] leading-[18px] font-bold",
        abnormal && "text-stale-label"
      )}
    >
      <StateMarker state={state} />
      {text}
    </span>
  )
}

export function LiveStateLine({
  player,
  className,
}: {
  player: LivePlayerApi
  className?: string
}) {
  const { state, now } = player
  const headline =
    state.kind === "live"
      ? stateHeadline(state)
      : state.kind === "offline"
        ? "Offline"
        : null
  const detail = state.kind === "live" ? stateDetail(state, now) : null
  const source = state.kind === "offline" ? null : SOURCE_LABEL[player.source]
  const caption = [detail, source].filter(Boolean).join(" · ")
  return (
    <p
      aria-live="polite"
      className={cn(
        "flex min-w-0 items-center gap-2 text-[15px] leading-[18px]",
        className
      )}
    >
      <StateMarker state={state} />
      {headline && (
        <span
          className={cn(
            "shrink-0 font-bold",
            isAbnormal(state) ? "text-stale-label" : "text-text-1"
          )}
        >
          {headline}
        </span>
      )}
      {caption && <span className="truncate text-text-2">{caption}</span>}
    </p>
  )
}

type ControlProps = {
  icon: LucideIcon
  label: string
  text: string
  keys: Keys
  disabled?: boolean
  onClick: () => void
}

function Control({
  icon: Icon,
  label,
  text,
  keys,
  disabled,
  onClick,
}: ControlProps) {
  const shortcut = keysLabel(keys)
  return (
    <Button
      variant="ghost"
      aria-label={label}
      aria-keyshortcuts={shortcut}
      disabled={disabled}
      onClick={onClick}
      className="h-8 flex-1 gap-2 rounded-[2px] border border-hairline-strong px-3 text-[13px] leading-4 text-text-1 hover:bg-surface-3 sm:flex-none dark:hover:bg-surface-3 pointer-coarse:h-[var(--touch-target)]"
    >
      <Icon className="size-3.5" strokeWidth={1.5} />
      <span>{text}</span>
      <Kbd
        aria-hidden
        className="h-4 min-w-4 rounded-[2px] border border-hairline bg-transparent px-1 text-xs font-normal text-text-2 pointer-coarse:hidden"
      >
        {shortcut}
      </Kbd>
    </Button>
  )
}

type LiveControlsProps = {
  player: LivePlayerApi
  canSnapshot: boolean
  onSnapshot: () => void
  fullscreen: { active: boolean; supported: boolean; toggle: () => void }
  className?: string
}

export function LiveControls({
  player,
  canSnapshot,
  onSnapshot,
  fullscreen,
  className,
}: LiveControlsProps) {
  return (
    <div className={cn("flex items-center gap-2", className)}>
      <Control
        icon={player.paused ? Play : Pause}
        label={player.paused ? "Resume live view" : "Pause live view"}
        text={player.paused ? "Resume" : "Pause"}
        keys={KEYMAP.pauseLive}
        disabled={!player.canPause}
        onClick={player.togglePause}
      />
      <Control
        icon={ImageDown}
        label="Save snapshot"
        text="Snapshot"
        keys={KEYMAP.snapshot}
        disabled={!canSnapshot}
        onClick={onSnapshot}
      />
      {fullscreen.supported && (
        <Control
          icon={fullscreen.active ? Minimize2 : Maximize2}
          label={fullscreen.active ? "Exit full screen" : "Full screen"}
          text={fullscreen.active ? "Exit full screen" : "Full screen"}
          keys={KEYMAP.fullScreen}
          onClick={fullscreen.toggle}
        />
      )}
    </div>
  )
}
