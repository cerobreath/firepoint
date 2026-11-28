import { useState } from "react"

import { Button } from "@/components/ui/button"
import { useAuthConfig } from "@/lib/api/auth/get-auth-config"

import { AccessTokenForm } from "./access-token-form"
import { MicrosoftSignInButton } from "./microsoft-sign-in-button"

type SignInActionsProps = {
  returnTo: string
  onSignedIn: () => void
}

export function SignInActions({ returnTo, onSignedIn }: SignInActionsProps) {
  const config = useAuthConfig()
  const [tokenOpen, setTokenOpen] = useState(false)
  const entra = config.isError ? false : (config.data?.entra ?? true)

  if (!entra)
    return (
      <div className="flex flex-col gap-3 pt-10">
        <AccessTokenForm onSignedIn={onSignedIn} />
      </div>
    )

  return (
    <div className="flex flex-col items-start gap-3 pt-10">
      <MicrosoftSignInButton returnTo={returnTo} />
      <div className="flex w-full max-w-[400px] items-baseline justify-between gap-4">
        <p className="text-[15px] leading-5 text-ops-muted">
          Use your work or school account.
        </p>
        {!tokenOpen && (
          <Button
            variant="link"
            size="xs"
            onClick={() => setTokenOpen(true)}
            className="h-auto p-0 text-[13px] text-ops-muted underline decoration-ops-line underline-offset-4 hover:text-ops-text focus-visible:ring-ops-text/40"
          >
            Use access token
          </Button>
        )}
      </div>
      {tokenOpen && (
        <div className="w-full pt-3">
          <AccessTokenForm onSignedIn={onSignedIn} />
        </div>
      )}
    </div>
  )
}
