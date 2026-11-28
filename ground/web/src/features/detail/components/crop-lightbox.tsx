import "yet-another-react-lightbox/styles.css"
import "yet-another-react-lightbox/plugins/captions.css"
import "yet-another-react-lightbox/plugins/counter.css"
import "yet-another-react-lightbox/plugins/thumbnails.css"

import { useState } from "react"
import Lightbox from "yet-another-react-lightbox"
import Captions from "yet-another-react-lightbox/plugins/captions"
import Counter from "yet-another-react-lightbox/plugins/counter"
import Thumbnails from "yet-another-react-lightbox/plugins/thumbnails"
import Zoom from "yet-another-react-lightbox/plugins/zoom"

import { useShouldReduceMotion } from "@/hooks/use-should-reduce-motion"
import { cn } from "@/lib/utils"

import {
  cropDescription,
  cropTitle,
  type GroundCrop,
} from "../utils/evidence-format"
import { formatObservedAt } from "../utils/timeline"

import { cropAlt } from "./evidence-crop"

const MAX_ZOOM = 8
const PIXELATED_ABOVE_ZOOM = 2
const MOTION = { fade: 150, swipe: 240, zoom: 240 } as const
const STILL = { fade: 0, swipe: 0, zoom: 0 } as const

type CropLightboxProps = {
  crops: GroundCrop[]
  index: number
  open: boolean
  onIndexChange: (index: number) => void
  onClose: () => void
  onClosed: () => void
}

export function CropLightbox({
  crops,
  index,
  open,
  onIndexChange,
  onClose,
  onClosed,
}: CropLightboxProps) {
  const reduceMotion = useShouldReduceMotion()
  const [pixelated, setPixelated] = useState(false)
  const several = crops.length > 1
  return (
    <Lightbox
      open={open}
      close={onClose}
      index={index}
      className={cn("es-lightbox", pixelated && "es-lightbox-pixelated")}
      slides={crops.map((crop) => ({
        src: crop.crop_url,
        alt: cropAlt(crop),
        title: cropTitle(crop, formatObservedAt(crop.observed_at)),
        description: cropDescription(crop),
      }))}
      plugins={
        several ? [Zoom, Captions, Counter, Thumbnails] : [Zoom, Captions]
      }
      animation={reduceMotion ? STILL : MOTION}
      zoom={{
        maxZoomPixelRatio: MAX_ZOOM,
        scrollToZoom: true,
        doubleClickMaxStops: 3,
      }}
      carousel={{ finite: true }}
      thumbnails={{ border: 1, borderRadius: 2, padding: 0, gap: 8 }}
      controller={{ closeOnBackdropClick: true }}
      on={{
        view: ({ index: current }) => onIndexChange(current),
        zoom: ({ zoom }) => setPixelated(zoom > PIXELATED_ABOVE_ZOOM),
        exited: onClosed,
      }}
    />
  )
}
