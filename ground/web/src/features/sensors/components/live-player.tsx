import {
  ImageDown,
  Maximize2,
  Minimize2,
  Pause,
  Play,
  type LucideIcon,
} from "lucide-react"

import { Button } from "@/components/ui/button"
import { Kbd } from "@/components/ui/kbd"
import { useKeyBindings } from "@/hooks/use-key-bindings"
import { KEYMAP } from "@/lib/keymap"
import { keysLabel, type Keys } from "@/lib/keys"
import { cn } from "@/lib/utils"
import type { Device } from "@/types/api"

import { useFullscreen } from "../hooks/use-fullscreen"
import { type PlayerImage, useLivePlayer } from "../hooks/use-live-player"
import {
  canDecodeFramesOffscreen,
  useMjpegCanvas,
} from "../hooks/use-mjpeg-canvas"
import { useSnapshot } from "../hooks/use-snapshot"
import {
  isDimmed,
  type PlayerState,
  SOURCE_LABEL,
  stateDetail,
  stateHeadline,
} from "../utils/live-view"

import { StaleTriangle } from "./sensor-glyph"

const ABNORMAL: ReadonlySet<PlayerState["kind"]> = new Set([
  "stalled",
  "offline",
  "unavailable",
])

const BUTTONS_IGNORE_SPACE = 'button, [role="button"], [role="link"], a'

export type LivePlayerLayout = "pane" | "page"

function StateMarker({ state }: { state: PlayerState }) {
  if (state.kind === "live")
    return <span aria-hidden className="size-2 shrink-0 rounded-full bg-live" />
  if (ABNORMAL.has(state.kind)) return <StaleTriangle />
  return <span aria-hidden className="size-2 shrink-0" />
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

type ControlProps = {
  icon: LucideIcon
  label: string
  text: string
  keys: Keys
  layout: LivePlayerLayout
  disabled?: boolean
  onClick: () => void
}

function Control({
  icon: Icon,
  label,
  text,
  keys,
  layout,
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
      className="h-7 gap-1.5 rounded-[2px] border border-hairline-strong px-2 text-[13px] leading-4 text-text-1 hover:bg-surface-3 dark:hover:bg-surface-3"
    >
      <Icon className="size-3.5" strokeWidth={1.5} />
      {layout === "page" && <span>{text}</span>}
      <Kbd
        aria-hidden
        className="h-4 min-w-4 rounded-[2px] border border-hairline bg-transparent px-1 text-xs font-normal text-text-2"
      >
        {shortcut}
      </Kbd>
    </Button>
  )
}

const frameMessage = (state: PlayerState, image: PlayerImage, now: number) =>
  image.kind === "none" || state.kind === "no-frames"
    ? stateDetail(state, now)
    : null

type LivePlayerProps = {
  device: Device
  layout: LivePlayerLayout
  className?: string
}

export function LivePlayer({ device, layout, className }: LivePlayerProps) {
  const player = useLivePlayer(device)
  const {
    ref: fullscreenRef,
    active: isFullscreen,
    supported: canFullscreen,
    toggle: toggleFullscreen,
  } = useFullscreen<HTMLElement>()
  const snapshot = useSnapshot(device.device_id)
  const { state, image, now } = player
  const message = frameMessage(state, image, now)
  const detail = message === null ? stateDetail(state, now) : null
  const showSource = state.kind !== "offline"
  const canSnapshot = player.hasFrame && !snapshot.saving
  const caption = [detail, showSource ? SOURCE_LABEL[player.source] : null]
    .filter(Boolean)
    .join(" · ")

  useKeyBindings([
    {
      keys: KEYMAP.fullScreen,
      run: toggleFullscreen,
      when: () => canFullscreen,
    },
    {
      keys: KEYMAP.pauseLive,
      run: player.togglePause,
      when: () => player.canPause,
      ignoreInside: BUTTONS_IGNORE_SPACE,
    },
    {
      keys: KEYMAP.snapshot,
      run: () => void snapshot.save(),
      when: () => canSnapshot,
    },
  ])

  return (
    <section
      ref={fullscreenRef}
      aria-label={`Live view, ${device.device_id}`}
      className={cn(
        "flex flex-col border border-hairline bg-surface-1",
        isFullscreen && "h-full border-0 bg-black",
        className
      )}
    >
      <div
        className={cn(
          "relative w-full overflow-hidden bg-black",
          isFullscreen ? "min-h-0 flex-1" : "aspect-video"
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
        {message && (
          <p className="absolute inset-0 flex items-center justify-center px-6 text-center text-[15px] leading-[18px] text-ops-muted">
            {message}
          </p>
        )}
      </div>
      <div className="flex h-[60px] shrink-0 flex-col justify-center gap-1 border-t border-hairline bg-surface-1 px-3">
        <div className="flex items-center justify-between gap-3">
          <p
            aria-live="polite"
            className={cn(
              "flex min-w-0 items-center gap-2 text-[15px] leading-[18px] font-bold",
              ABNORMAL.has(state.kind) ? "text-stale-label" : "text-text-1"
            )}
          >
            <StateMarker state={state} />
            <span className="truncate">{stateHeadline(state)}</span>
          </p>
          <div className="flex shrink-0 items-center gap-1.5">
            <Control
              icon={player.paused ? Play : Pause}
              label={player.paused ? "Resume live view" : "Pause live view"}
              text={player.paused ? "Resume" : "Pause"}
              keys={KEYMAP.pauseLive}
              layout={layout}
              disabled={!player.canPause}
              onClick={player.togglePause}
            />
            <Control
              icon={ImageDown}
              label="Save snapshot"
              text="Snapshot"
              keys={KEYMAP.snapshot}
              layout={layout}
              disabled={!canSnapshot}
              onClick={() => void snapshot.save()}
            />
            {canFullscreen && (
              <Control
                icon={isFullscreen ? Minimize2 : Maximize2}
                label={isFullscreen ? "Exit full screen" : "Full screen"}
                text={isFullscreen ? "Exit full screen" : "Full screen"}
                keys={KEYMAP.fullScreen}
                layout={layout}
                onClick={toggleFullscreen}
              />
            )}
          </div>
        </div>
        <p className="truncate pl-4 text-[13px] leading-4 text-text-2">
          {caption}
        </p>
      </div>
    </section>
  )
}
