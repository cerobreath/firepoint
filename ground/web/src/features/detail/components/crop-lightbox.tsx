import { ImageLightbox, type ImageLightboxProps } from "@/lib/image-lightbox"

import {
  cropDescription,
  cropTitle,
  type GroundCrop,
} from "../utils/evidence-format"
import { formatObservedAt } from "../utils/timeline"

import { cropAlt } from "./evidence-crop"

type CropLightboxProps = Omit<ImageLightboxProps, "images"> & {
  crops: GroundCrop[]
}

export function CropLightbox({ crops, ...viewer }: CropLightboxProps) {
  return (
    <ImageLightbox
      {...viewer}
      images={crops.map((crop) => ({
        src: crop.crop_url,
        alt: cropAlt(crop),
        title: cropTitle(crop, formatObservedAt(crop.observed_at)),
        description: cropDescription(crop),
      }))}
    />
  )
}
