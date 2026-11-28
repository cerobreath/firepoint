import { MicrosoftSignInButton } from "./microsoft-sign-in-button"

export function SignInActions({ returnTo }: { returnTo: string }) {
  return (
    <div className="flex flex-col items-start gap-3 pt-10">
      <MicrosoftSignInButton returnTo={returnTo} />
      <p className="text-[15px] leading-5 text-ops-muted">
        Use your work or school account.
      </p>
    </div>
  )
}
