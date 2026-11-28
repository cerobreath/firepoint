import { useState } from "react"
import { toast } from "sonner"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field"
import {
  Item,
  ItemContent,
  ItemDescription,
  ItemGroup,
  ItemMedia,
  ItemTitle,
} from "@/components/ui/item"
import { Progress } from "@/components/ui/progress"
import { Separator } from "@/components/ui/separator"
import { Skeleton } from "@/components/ui/skeleton"
import { Spinner } from "@/components/ui/spinner"
import { Textarea } from "@/components/ui/textarea"
import { useCandidate } from "@/lib/api/candidates/get-candidate"
import {
  isReviewConflict,
  useReviewCandidate,
} from "@/lib/api/candidates/review-candidate"
import type { Evidence, MonteCarlo, ReviewStatus } from "@/types/api"
import {
  formatUtc,
  pct,
  placeLabel,
  SENSOR_LABEL,
  SENSOR_NAME,
  STATUS_LABEL,
} from "@/utils/format"

type CandidateDetailProps = {
  candidateKey: string
  canReview: boolean
}

type EvidenceRow = { lead: Evidence; count: number }

const groupEvidence = (evidence: Evidence[]): EvidenceRow[] => {
  const rows: EvidenceRow[] = []
  const thermal = new Map<string, EvidenceRow>()
  for (const e of [...evidence].sort((a, b) =>
    b.observed_at.localeCompare(a.observed_at)
  )) {
    if (e.sensor !== "thermal-ground") {
      rows.push({ lead: e, count: 1 })
      continue
    }
    const key = e.device_id ?? e.source
    const row = thermal.get(key)
    if (row) row.count += 1
    else {
      const r = { lead: e, count: 1 }
      thermal.set(key, r)
      rows.push(r)
    }
  }
  return rows
}

function Robustness({ mc }: { mc: MonteCarlo | null }) {
  if (!mc)
    return (
      <p className="text-sm text-muted-foreground">
        Monte Carlo robustness: computing…
      </p>
    )
  return (
    <Field>
      <FieldLabel>
        Monte Carlo robustness
        <span className="font-normal text-muted-foreground">
          {mc.draws} draws · positions and detections resampled
        </span>
      </FieldLabel>
      <Progress
        value={mc.top_n_rate * 100}
        aria-label={`top-${mc.top_n} rate`}
      />
      <FieldDescription>
        top-{mc.top_n} in <b>{pct(mc.top_n_rate)}</b> of draws · survives{" "}
        <b>{pct(mc.survival)}</b>
        {mc.score_p10 !== undefined && (
          <>
            {" "}
            · score p10–p90{" "}
            <b>
              {mc.score_p10}–{mc.score_p90}
            </b>{" "}
            · median rank <b>{mc.rank_p50}</b>
          </>
        )}
      </FieldDescription>
    </Field>
  )
}

export function CandidateDetail({
  candidateKey,
  canReview,
}: CandidateDetailProps) {
  const candidate = useCandidate({ candidateKey })
  const [note, setNote] = useState("")
  const review = useReviewCandidate({
    mutationConfig: {
      onSuccess: (r) => {
        setNote("")
        toast.success(
          `Candidate marked ${STATUS_LABEL[r.status].toLowerCase()}`
        )
      },
      onError: (e) => {
        if (isReviewConflict(e))
          toast.warning("Someone reviewed this candidate meanwhile. Reloaded.")
      },
    },
  })

  if (candidate.isPending)
    return (
      <Card className="m-3">
        <CardContent className="flex flex-col gap-2">
          <Skeleton className="h-6 w-2/3" />
          <Skeleton className="h-24 w-full" />
        </CardContent>
      </Card>
    )
  if (candidate.isError || !candidate.data)
    return (
      <Alert variant="destructive" className="m-3">
        <AlertTitle>Candidate unavailable</AlertTitle>
        <AlertDescription>
          It may have been merged into another one.
        </AlertDescription>
      </Alert>
    )

  const p = candidate.data.properties
  const submit = (status: ReviewStatus) =>
    review.mutate({
      candidateKey,
      data: {
        status,
        note: note.trim() || null,
        expected_revision: p.revision,
      },
    })

  return (
    <Card className="m-3 gap-4" aria-label="Candidate detail">
      <CardHeader>
        <CardTitle>
          #{p.rank} {placeLabel(p.centroid, p.nearest_site)}
        </CardTitle>
        <CardDescription>
          score {p.score.toFixed(1)} · fused confidence {pct(p.confidence)} ·
          rev {p.revision}
        </CardDescription>
        <CardAction>
          <Badge
            variant={
              p.status === "rejected"
                ? "destructive"
                : p.status === "confirmed"
                  ? "default"
                  : "outline"
            }
          >
            {STATUS_LABEL[p.status]}
          </Badge>
        </CardAction>
      </CardHeader>

      <CardContent className="flex flex-col gap-4">
        <ul className="list-disc pl-5 text-sm text-muted-foreground">
          {p.rationale.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>

        <Robustness mc={p.mc} />

        <Separator />

        <ItemGroup aria-label="Evidence">
          {groupEvidence(p.evidence).map(({ lead: e, count }) => (
            <Item key={e.evidence_id} size="sm" variant="outline">
              <ItemMedia variant="image">
                {e.crop_url ? (
                  <img
                    src={e.crop_url}
                    alt={`thermal crop ${formatUtc(e.observed_at)}`}
                  />
                ) : (
                  <Badge variant="secondary">{SENSOR_LABEL[e.sensor]}</Badge>
                )}
              </ItemMedia>
              <ItemContent className="min-w-0">
                <ItemTitle>
                  {SENSOR_NAME[e.sensor]} · {e.kind.replace(/_/g, " ")}
                  {count > 1 && <Badge variant="secondary">×{count}</Badge>}
                </ItemTitle>
                <ItemDescription>
                  {count > 1 ? "latest " : ""}
                  {formatUtc(e.observed_at)} · {e.magnitude.toFixed(2)}{" "}
                  {e.magnitude_unit} · conf {pct(e.confidence)} · ±
                  {Math.round(e.position_uncertainty_m)} m
                </ItemDescription>
                <ItemDescription className="truncate">
                  {e.source}
                  {typeof e.attrs?.position_source === "string" &&
                    ` · position: ${e.attrs.position_source}`}
                </ItemDescription>
              </ItemContent>
            </Item>
          ))}
        </ItemGroup>

        {p.reviews && p.reviews.length > 0 && (
          <div
            className="flex flex-col gap-1 text-xs text-muted-foreground"
            aria-label="Review history"
          >
            {p.reviews.map((r) => (
              <span key={`${r.at}-${r.to_status}`}>
                {formatUtc(r.at)} · {r.actor}: {STATUS_LABEL[r.from_status]} →{" "}
                <b>{STATUS_LABEL[r.to_status]}</b>
                {r.note ? ` — ${r.note}` : ""}
              </span>
            ))}
          </div>
        )}
      </CardContent>

      <CardFooter className="flex-col items-stretch gap-3">
        <Field>
          <FieldLabel htmlFor="review-note">Note for the field team</FieldLabel>
          <Textarea
            id="review-note"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            disabled={!canReview || review.isPending}
            placeholder={
              canReview ? "optional" : "sign in as operator to review"
            }
            maxLength={2000}
          />
        </Field>
        <div className="flex gap-2">
          <Button
            className="flex-1"
            disabled={!canReview || review.isPending}
            onClick={() => submit("confirmed")}
          >
            {review.isPending && <Spinner />}Confirm
          </Button>
          <Button
            className="flex-1"
            variant="destructive"
            disabled={!canReview || review.isPending}
            onClick={() => submit("rejected")}
          >
            Reject
          </Button>
          <Button
            variant="outline"
            disabled={
              !canReview || review.isPending || p.status === "pending_review"
            }
            onClick={() => submit("pending_review")}
          >
            Reopen
          </Button>
        </div>
      </CardFooter>
    </Card>
  )
}
