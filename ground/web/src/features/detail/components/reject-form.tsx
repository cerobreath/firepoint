import { useId } from "react"

import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { useDecisionInProgress } from "@/lib/decision-activity"

import { REJECT_REASONS, type RejectReason } from "../utils/review-status"

const isRejectReason = (value: string): value is RejectReason =>
  REJECT_REASONS.some((reason) => reason === value)

type RejectFormProps = {
  reason: RejectReason | null
  note: string
  busy: boolean
  onReasonChange: (reason: RejectReason | null) => void
  onNoteChange: (note: string) => void
  onSubmit: () => void
  onCancel: () => void
}

const NOTE_MAX = 2000

export function RejectForm({
  reason,
  note,
  busy,
  onReasonChange,
  onNoteChange,
  onSubmit,
  onCancel,
}: RejectFormProps) {
  const titleId = useId()
  useDecisionInProgress(true)
  return (
    <section aria-labelledby={titleId} className="flex flex-col gap-4">
      <h3
        id={titleId}
        className="pt-1 text-[15px] leading-[21px] font-bold text-text-1"
      >
        Why reject?
      </h3>
      <ToggleGroup
        type="single"
        aria-labelledby={titleId}
        spacing={2}
        value={reason ?? ""}
        onValueChange={(value) =>
          onReasonChange(isRejectReason(value) ? value : null)
        }
        className="-mt-1 w-full flex-wrap gap-x-2 gap-y-2"
      >
        {REJECT_REASONS.map((option) => (
          <ToggleGroupItem
            key={option}
            value={option}
            className="h-8 rounded-[2px] border border-hairline px-4 text-sm leading-[18px] font-normal text-text-2 hover:bg-surface-3 hover:text-text-1 data-[state=on]:border-hairline-strong data-[state=on]:bg-surface-3 data-[state=on]:text-text-1"
          >
            {option}
          </ToggleGroupItem>
        ))}
      </ToggleGroup>
      <Textarea
        aria-label="Note"
        placeholder="Add a note (optional)"
        value={note}
        maxLength={NOTE_MAX}
        onChange={(event) => onNoteChange(event.target.value)}
        className="h-[72px] min-h-[72px] resize-none rounded-[2px] border-hairline bg-surface-2 px-3 py-2.5 text-sm leading-[19px] text-text-1 placeholder:text-text-2 md:text-sm dark:bg-surface-2"
      />
      <div className="flex items-center gap-2">
        <Button
          disabled={!reason || busy}
          onClick={onSubmit}
          className="h-9 w-[180px] rounded-[2px] bg-primary text-[15px] font-bold text-primary-foreground hover:bg-primary/90"
        >
          Reject detection
        </Button>
        <Button
          variant="ghost"
          aria-keyshortcuts="Escape"
          onClick={onCancel}
          className="h-9 w-[88px] rounded-[2px] text-[15px] font-bold text-text-1 hover:bg-surface-3"
        >
          Cancel
        </Button>
      </div>
    </section>
  )
}
