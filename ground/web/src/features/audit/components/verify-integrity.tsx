import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { useReviewsVerification } from "@/lib/api/reviews/get-reviews-verification"
import type { AuditVerdict } from "@/types/api"

const entriesText = (count: number) =>
  `${count} ${count === 1 ? "entry" : "entries"}`

export const verdictText = (verdict: AuditVerdict) =>
  verdict.ok
    ? `Chain verified · ${entriesText(verdict.checked)}`
    : `Chain broken at entry #${verdict.first_bad_seq ?? verdict.checked + 1}`

function VerdictGlyph({ ok }: { ok: boolean }) {
  return (
    <svg aria-hidden viewBox="0 0 8 8" className="size-2 shrink-0">
      {ok ? (
        <circle cx="4" cy="4" r="2.33" className="fill-live" />
      ) : (
        <path d="M4 1 7.33 7H.67Z" className="fill-stale" />
      )}
    </svg>
  )
}

export function VerifyIntegrity() {
  const verify = useReviewsVerification({
    queryConfig: { enabled: false, gcTime: 0, retry: false },
  })
  const verdict = verify.isError ? undefined : verify.data
  return (
    <span className="flex items-center gap-4">
      <Button
        variant="ghost"
        disabled={verify.isFetching}
        onClick={() => verify.refetch()}
        className="h-auto gap-1.5 rounded-xs p-0 text-[13px] leading-[17px] font-normal text-primary hover:bg-transparent hover:text-text-1 hover:underline dark:hover:bg-transparent"
      >
        {verify.isFetching && <Spinner className="size-3" />}
        Verify integrity
      </Button>
      <output aria-live="polite" className="flex items-center gap-1.5">
        {verdict && (
          <>
            <VerdictGlyph ok={verdict.ok} />
            <span
              className={
                verdict.ok
                  ? "text-[13px] leading-[17px] text-text-1"
                  : "text-[13px] leading-[17px] text-stale-label"
              }
            >
              {verdictText(verdict)}
            </span>
          </>
        )}
        {verify.isError && (
          <span className="text-[13px] leading-[17px] text-stale-label">
            Integrity check failed to run
          </span>
        )}
      </output>
    </span>
  )
}
