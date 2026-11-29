import { AnimatePresence, m } from "framer-motion"
import { PanelRightClose, PanelRightOpen } from "lucide-react"
import type { ReactNode } from "react"

import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { useCropRefresh } from "@/hooks/use-crop-refresh"
import { useNow } from "@/hooks/use-now"
import { useWhoami } from "@/lib/api/auth/get-whoami"
import { useCandidate } from "@/lib/api/candidates/get-candidate"
import { isNotFound } from "@/lib/api-error"
import { DURATION, productive } from "@/lib/motion"
import type { CandidateDetailProperties } from "@/types/api"

import { useDecision } from "../hooks/use-decision"
import { useDecisionShortcuts } from "../hooks/use-decision-shortcuts"
import { useDelayedFlag } from "../hooks/use-delayed-flag"
import { usePassability } from "../hooks/use-passability"
import { isReopenedBySystem } from "../utils/review-status"

import { AccessSection } from "./access-section"
import { CameraTaskSection } from "./camera-task-section"
import { ConflictAlert } from "./conflict-alert"
import { DecisionFooter, ReadOnlyFooter } from "./decision-footer"
import { DetailHeader } from "./detail-header"
import { stateChange } from "./detail-motion"
import { EvidenceSection } from "./evidence-section"
import { LoadError } from "./load-error"
import { ReviewHistory } from "./review-history"
import { SpecGrid } from "./spec-grid"

export type DetailPaneProps = {
  candidateKey: string | null
  collapsed: boolean
  onCollapsedChange: (collapsed: boolean) => void
  onSelectCandidate: (key: string) => void
}

const LABEL_REFRESH_MS = 30_000
export const SKELETON_DELAY_MS = 1000

function CollapsedRail({
  candidateKey,
  onExpand,
}: {
  candidateKey: string | null
  onExpand: () => void
}) {
  const candidate = useCandidate({
    candidateKey: candidateKey ?? "",
    queryConfig: { enabled: candidateKey !== null },
  })
  const rank = candidate.data?.properties.rank
  return (
    <aside
      aria-label="Detection detail"
      className="flex h-full w-12 shrink-0 flex-col items-center gap-2 border-l border-hairline bg-surface-1 pt-3"
    >
      <Button
        variant="ghost"
        size="icon-xs"
        aria-label="Expand detail"
        className="size-6 rounded-[2px] border border-hairline text-text-2 hover:bg-surface-3 hover:text-text-1"
        onClick={onExpand}
      >
        <PanelRightOpen className="size-3.5" strokeWidth={1.25} />
      </Button>
      {rank !== undefined && (
        <span
          aria-label={`Selected detection ${rank}`}
          className="text-[13px] leading-[18px] text-text-2"
        >
          {String(rank).padStart(2, "0")}
        </span>
      )}
    </aside>
  )
}

function PaneShell({
  children,
  onCollapse,
}: {
  children: ReactNode
  onCollapse?: () => void
}) {
  return (
    <aside
      aria-label="Detection detail"
      className="flex h-full w-[360px] shrink-0 flex-col border-l border-hairline bg-surface-1 text-text-1"
    >
      {onCollapse && (
        <div className="flex justify-start px-4 pt-3">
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
      )}
      {children}
    </aside>
  )
}

function PaneSkeleton() {
  return (
    <div
      aria-busy
      aria-label="Loading detection"
      className="flex flex-col gap-3 px-4 pt-3"
    >
      <Skeleton className="h-[18px] w-10 bg-surface-3" />
      <Skeleton className="h-[27px] w-2/3 bg-surface-3" />
      <Skeleton className="h-[17px] w-1/3 bg-surface-3" />
      <Skeleton className="h-24 w-full bg-surface-3" />
    </div>
  )
}

type CandidateViewProps = {
  candidateKey: string
  candidate: CandidateDetailProperties
  canReview: boolean
  readOnly: boolean
  refetch: () => unknown
  onCollapse: () => void
  onSelectCandidate: (key: string) => void
}

function CandidateView({
  candidateKey,
  candidate,
  canReview,
  readOnly,
  refetch,
  onCollapse,
  onSelectCandidate,
}: CandidateViewProps) {
  const now = useNow(LABEL_REFRESH_MS)
  const decision = useDecision({ candidateKey, candidate, refetch })
  const assessment = usePassability({ candidateKey, candidate, refetch })
  const refreshCrop = useCropRefresh(refetch)
  const merged = !candidate.active
  const reviewable = canReview && !merged

  useDecisionShortcuts(
    {
      onConfirm: decision.confirm,
      onReject: decision.openReject,
      onUndo: decision.undo ? decision.undoConfirm : undefined,
      onCancel: decision.rejecting ? decision.cancelReject : undefined,
    },
    reviewable
  )

  const reopened = !decision.undo && isReopenedBySystem(candidate)
  const showHistory =
    !merged && !decision.undo && (candidate.status === "confirmed" || reopened)
  const conflict = merged ? null : (decision.conflict ?? assessment.conflict)
  const reviewAgain = decision.conflict
    ? decision.reviewAgain
    : assessment.reviewAgain
  const showContext = reopened || showHistory || conflict !== null

  return (
    <aside
      aria-label="Detection detail"
      className="flex h-full w-[360px] shrink-0 flex-col border-l border-hairline bg-surface-1 text-text-1"
    >
      <div className="min-h-0 flex-1 overflow-y-auto">
        <DetailHeader
          candidate={candidate}
          now={now}
          onCollapse={onCollapse}
          onSelectCandidate={onSelectCandidate}
        />
        <SpecGrid candidate={candidate} />
        <EvidenceSection
          evidence={candidate.evidence}
          initiallyHidden={merged}
          onCropExpired={refreshCrop}
        />
        <CameraTaskSection candidate={candidate} now={now} />
        <AccessSection
          candidate={candidate}
          assessment={assessment}
          editable={reviewable}
          now={now}
        />
        <AnimatePresence initial={false}>
          {showContext && (
            <m.div
              key="context"
              variants={stateChange}
              initial="initial"
              animate="animate"
              exit="exit"
              className="flex flex-col gap-4 p-4"
            >
              {reopened && (
                <p className="rounded-[2px] border border-hairline p-3 text-sm leading-[19px] text-text-1">
                  Reopened by the system: new evidence after the rejection
                </p>
              )}
              {showHistory && (
                <ReviewHistory reviews={candidate.reviews} now={now} />
              )}
              {conflict && (
                <ConflictAlert
                  seen={conflict.seen}
                  current={candidate}
                  onReviewAgain={reviewAgain}
                />
              )}
            </m.div>
          )}
        </AnimatePresence>
      </div>
      {reviewable && (
        <DecisionFooter decision={decision} candidate={candidate} />
      )}
      {readOnly && !merged && <ReadOnlyFooter />}
    </aside>
  )
}

function ExpandedPane({
  candidateKey,
  onCollapse,
  onSelectCandidate,
}: {
  candidateKey: string
  onCollapse: () => void
  onSelectCandidate: (key: string) => void
}) {
  const candidate = useCandidate({ candidateKey })
  const whoami = useWhoami()
  const canReview = whoami.data?.can_review === true
  const readOnly = whoami.data?.can_review === false
  const showSkeleton = useDelayedFlag(candidate.isPending, SKELETON_DELAY_MS)

  if (candidate.isPending)
    return (
      <PaneShell onCollapse={onCollapse}>
        {showSkeleton && <PaneSkeleton />}
      </PaneShell>
    )
  if (isNotFound(candidate.error))
    return (
      <PaneShell onCollapse={onCollapse}>
        <div className="flex flex-col gap-1 px-4 pt-3">
          <h2 className="text-[17px] leading-[22px] font-bold text-text-1">
            Detection unavailable
          </h2>
          <p className="text-sm leading-[19px] text-text-2">
            It may have been merged or retired. Pick another detection.
          </p>
        </div>
      </PaneShell>
    )
  if (!candidate.data)
    return (
      <PaneShell onCollapse={onCollapse}>
        <LoadError
          onRetry={() => void candidate.refetch()}
          className="px-4 pt-3"
        >
          This detection could not be loaded.
        </LoadError>
      </PaneShell>
    )
  return (
    <CandidateView
      candidateKey={candidateKey}
      candidate={candidate.data.properties}
      canReview={canReview}
      readOnly={readOnly}
      refetch={candidate.refetch}
      onCollapse={onCollapse}
      onSelectCandidate={onSelectCandidate}
    />
  )
}

const PANE_WIDTH = { expanded: 360, collapsed: 48 } as const

export function DetailPane({
  candidateKey,
  collapsed,
  onCollapsedChange,
  onSelectCandidate,
}: DetailPaneProps) {
  return (
    <m.div
      className="h-full shrink-0 overflow-hidden"
      initial={false}
      animate={{
        width: collapsed ? PANE_WIDTH.collapsed : PANE_WIDTH.expanded,
      }}
      transition={productive(DURATION.panel)}
    >
      {collapsed ? (
        <CollapsedRail
          candidateKey={candidateKey}
          onExpand={() => onCollapsedChange(false)}
        />
      ) : candidateKey === null ? (
        <PaneShell onCollapse={() => onCollapsedChange(true)}>
          <p className="px-4 pt-3 text-sm leading-[19px] text-text-2">
            Select a detection on the map or in the list.
          </p>
        </PaneShell>
      ) : (
        <ExpandedPane
          key={candidateKey}
          candidateKey={candidateKey}
          onCollapse={() => onCollapsedChange(true)}
          onSelectCandidate={onSelectCandidate}
        />
      )}
    </m.div>
  )
}
