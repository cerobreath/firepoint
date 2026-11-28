import { PanelRightClose } from "lucide-react"

import { Button } from "@/components/ui/button"
import type { CandidateDetailProperties } from "@/types/api"

import { candidateTitle, formatRank } from "../utils/labels"
import { rationaleSentences } from "../utils/rationale"

import { StatusLine } from "./status-line"

type DetailHeaderProps = {
  candidate: CandidateDetailProperties
  now: number
  onCollapse: () => void
  onSelectCandidate: (key: string) => void
}

export function DetailHeader({
  candidate,
  now,
  onCollapse,
  onSelectCandidate,
}: DetailHeaderProps) {
  const sentences = rationaleSentences(candidate)
  return (
    <header className="flex flex-col gap-2 border-b border-hairline px-4 pt-3 pb-4">
      <div className="flex items-center justify-between">
        <span className="text-[13px] leading-[18px] text-text-2">
          {formatRank(candidate.rank)}
        </span>
        <Button
          variant="ghost"
          size="icon-xs"
          aria-label="Collapse detail"
          className="size-6 rounded-[2px] border border-hairline text-text-2 hover:bg-surface-3 hover:text-text-1"
          onClick={onCollapse}
        >
          <PanelRightClose className="size-3.5" strokeWidth={1.25} />
        </Button>
      </div>
      <h2 className="text-[21px] leading-[27px] font-bold text-text-1">
        {candidateTitle(candidate)}
      </h2>
      <StatusLine
        candidate={candidate}
        now={now}
        onSelectCandidate={onSelectCandidate}
      />
      {sentences.length > 0 && (
        <section
          aria-label="Why ranked"
          className="flex flex-col gap-0.5 pt-1 text-sm leading-[19px]"
        >
          <h3 className="text-text-1">Why ranked</h3>
          {sentences.map((sentence) => (
            <p key={sentence} className="text-text-2">
              {sentence}
            </p>
          ))}
        </section>
      )}
    </header>
  )
}
