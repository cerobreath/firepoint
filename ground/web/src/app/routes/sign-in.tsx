import { Navigate, useNavigate, useSearchParams } from "react-router"

import brandMark from "@/assets/sign-in/emergencysky-mark.svg"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { paths } from "@/config/paths"
import { useWhoami } from "@/features/auth/api/get-whoami"
import { SignInActions } from "@/features/auth/components/sign-in-actions"
import { SignInHero } from "@/features/auth/components/sign-in-hero"
import { signInErrorMessage } from "@/features/auth/utils/sign-in-error"
import { safeReturnTo } from "@/utils/return-to"

const ENTER =
  "motion-safe:animate-in motion-safe:fade-in-0 motion-safe:slide-in-from-bottom-2 motion-safe:duration-700 motion-safe:fill-mode-both"

export default function SignInRoute() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const whoami = useWhoami()
  const returnTo =
    safeReturnTo(params.get("return_to")) ?? paths.dashboard.getHref()
  const error = signInErrorMessage(params.get("error"))

  if (whoami.data) return <Navigate replace to={returnTo} />

  return (
    <div className="dark flex min-h-svh bg-ops-ground font-display text-ops-text antialiased">
      <main className="flex w-full flex-col px-8 py-12 sm:p-16 lg:w-[560px] lg:shrink-0">
        <div
          className={`flex items-center gap-2.5 ${ENTER} motion-safe:delay-200`}
        >
          <img src={brandMark} alt="" width={28} height={28} />
          <span className="text-lg leading-6 font-bold">EmergencySky</span>
        </div>

        <div className="flex max-w-[400px] flex-col pt-16 lg:pt-[132px]">
          <div className={`flex flex-col gap-4 ${ENTER} motion-safe:delay-300`}>
            <h1 className="text-[34px] leading-10 font-bold">
              Satellite detections, ranked for review
            </h1>
            <p className="text-base leading-6 text-ops-muted">
              Sentinel-1, 2, 3 and thermal ground sensors in one queue. An
              operator confirms every result.
            </p>
          </div>

          {error && (
            <Alert
              variant="destructive"
              className="mt-8 rounded-none border-[#7a3b2e] bg-[#24130e] text-[#f3c9bc] *:data-[slot=alert-description]:text-[#f3c9bc]"
            >
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}

          <div className={`${ENTER} motion-safe:delay-500`}>
            <SignInActions
              returnTo={returnTo}
              onSignedIn={() => navigate(returnTo, { replace: true })}
            />
          </div>

          <div
            className={`flex flex-col gap-5 pt-8 ${ENTER} motion-safe:delay-700`}
          >
            <div className="h-px w-full bg-ops-line" />
            <p className="text-sm leading-5 text-ops-muted">
              Authorized use only. Activity is logged.
              <br />
              No access? Ask your administrator.
            </p>
          </div>
        </div>

        <p className="mt-auto pt-16 text-[13px] leading-4 text-ops-muted">
          CASSINI Hackathon 2026 · Fire Point challenge
        </p>
      </main>
      <SignInHero className="hidden min-h-svh flex-1 lg:block" />
    </div>
  )
}
