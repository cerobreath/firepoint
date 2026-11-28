import { AnimatePresence, m } from "framer-motion"
import { ChevronDown } from "lucide-react"
import { useState } from "react"

import { Button } from "@/components/ui/button"
import type { Evidence } from "@/types/api"

import { crossFade } from "./detail-motion"
import type { CropExpiredHandler } from "./evidence-crop"
import { EvidenceList } from "./evidence-list"
import { EvidenceSwimlane } from "./evidence-swimlane"

type EvidenceView = "hidden" | "timeline" | "list"

const TOGGLE_LABEL: Record<EvidenceView, string> = {
  hidden: "Show evidence",
  timeline: "Show list",
  list: "Show timeline",
}

const NEXT_VIEW: Record<EvidenceView, EvidenceView> = {
  hidden: "timeline",
  timeline: "list",
  list: "timeline",
}

type EvidenceSectionProps = {
  evidence: Evidence[]
  initiallyHidden?: boolean
  onCropExpired: CropExpiredHandler
}

export function EvidenceSection({
  evidence,
  initiallyHidden = false,
  onCropExpired,
}: EvidenceSectionProps) {
  const [view, setView] = useState<EvidenceView>(
    initiallyHidden ? "hidden" : "timeline"
  )
  return (
    <section
      aria-label="Evidence"
      className="flex flex-col gap-3 border-b border-hairline px-4 pt-3 pb-3"
    >
      <div className="flex items-baseline justify-between">
        <h3 className="flex items-baseline gap-2 text-[15px] leading-[21px] text-text-1">
          Evidence
          <span className="text-sm leading-5 text-text-2">
            {evidence.length}
          </span>
        </h3>
        <span className="text-xs leading-4 text-text-2">UTC</span>
      </div>
      <AnimatePresence mode="wait" initial={false}>
        {view !== "hidden" && (
          <m.div
            key={view}
            variants={crossFade}
            initial="initial"
            animate="animate"
            exit="exit"
          >
            {view === "timeline" ? (
              <EvidenceSwimlane evidence={evidence} />
            ) : (
              <EvidenceList evidence={evidence} onCropExpired={onCropExpired} />
            )}
          </m.div>
        )}
      </AnimatePresence>
      <Button
        variant="ghost"
        aria-expanded={view === "hidden" ? false : undefined}
        className="h-[27px] w-fit gap-1 self-start rounded-[2px] px-0 text-sm leading-[19px] font-normal text-text-1 hover:bg-transparent hover:underline"
        onClick={() => setView(NEXT_VIEW[view])}
      >
        {TOGGLE_LABEL[view]}
        {view !== "list" && (
          <ChevronDown className="size-3" strokeWidth={1.5} />
        )}
      </Button>
    </section>
  )
}
