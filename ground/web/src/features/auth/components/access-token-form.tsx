import { useQueryClient } from "@tanstack/react-query"
import { useState } from "react"

import { Button } from "@/components/ui/button"
import {
  Field,
  FieldDescription,
  FieldError,
  FieldLabel,
} from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { getWhoami } from "@/lib/api/auth/get-whoami"
import { authKeys } from "@/lib/api/auth/keys"
import { getOperatorToken, setOperatorToken } from "@/lib/auth"
import { KEYMAP } from "@/lib/keymap"
import { matchesAny } from "@/lib/keys"

const MIN_TOKEN_LENGTH = 16

export function AccessTokenForm({ onSignedIn }: { onSignedIn: () => void }) {
  const queryClient = useQueryClient()
  const [token, setToken] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [checking, setChecking] = useState(false)

  const submit = async () => {
    const candidate = token.trim()
    if (candidate.length < MIN_TOKEN_LENGTH) {
      setError(`Access tokens are at least ${MIN_TOKEN_LENGTH} characters.`)
      return
    }
    setChecking(true)
    const previous = getOperatorToken()
    setOperatorToken(candidate)
    try {
      const me = await getWhoami()
      if (me.via !== "token") throw new Error("not a token principal")
      setError(null)
      await queryClient.invalidateQueries({ queryKey: authKeys.whoamiRoot })
      onSignedIn()
    } catch {
      setOperatorToken(previous)
      setError("Token rejected by the ground station.")
    } finally {
      setChecking(false)
    }
  }

  return (
    <div className="flex w-full max-w-[400px] items-end gap-2">
      <Field data-invalid={!!error} className="min-w-0 flex-1">
        <FieldLabel htmlFor="access-token" className="text-ops-text">
          Access token
        </FieldLabel>
        <Input
          id="access-token"
          type="password"
          autoComplete="off"
          value={token}
          aria-invalid={!!error}
          onChange={(e) => setToken(e.target.value)}
          onKeyDown={(e) => {
            if (matchesAny(e.nativeEvent, KEYMAP.submitField)) void submit()
          }}
          className="rounded-none border-ops-line bg-transparent text-ops-text focus-visible:border-ops-text"
        />
        {error ? (
          <FieldError>{error}</FieldError>
        ) : (
          <FieldDescription className="text-ops-muted">
            Issued by the ground station administrator. Stays in this browser.
          </FieldDescription>
        )}
      </Field>
      <Button
        onClick={submit}
        disabled={checking}
        className="mb-[26px] h-8 rounded-none bg-ops-text text-ops-ground hover:bg-ops-chalk"
      >
        Sign in
      </Button>
    </div>
  )
}
