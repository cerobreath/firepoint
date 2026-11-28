import { useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import {
  Field,
  FieldDescription,
  FieldError,
  FieldLabel,
} from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { getOperatorToken, setOperatorToken } from "@/lib/auth"

import { getWhoami, useWhoami } from "../api/get-whoami"

export function SignInDialog() {
  const whoami = useWhoami()
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const [token, setToken] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [checking, setChecking] = useState(false)

  if (whoami.data?.kind === "operator")
    return (
      <Button
        variant="outline"
        size="sm"
        onClick={() => {
          setOperatorToken(null)
          queryClient.invalidateQueries()
        }}
      >
        {whoami.data.name} · sign out
      </Button>
    )

  const submit = async () => {
    const candidate = token.trim()
    if (candidate.length < 16) {
      setError("Operator tokens are at least 16 characters.")
      return
    }
    setChecking(true)
    const previous = getOperatorToken()
    setOperatorToken(candidate)
    try {
      const me = await getWhoami()
      if (me.kind !== "operator") throw new Error("not an operator token")
      setOpen(false)
      setToken("")
      setError(null)
      toast.success(`Signed in as ${me.name}`)
      queryClient.invalidateQueries()
    } catch {
      setOperatorToken(previous)
      setError("Token rejected by the ground station.")
    } finally {
      setChecking(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="sm">Sign in</Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>Operator sign-in</DialogTitle>
          <DialogDescription>
            Reviews need an operator token. It stays in this browser only.
          </DialogDescription>
        </DialogHeader>
        <Field data-invalid={!!error}>
          <FieldLabel htmlFor="operator-token">Operator token</FieldLabel>
          <Input
            id="operator-token"
            type="password"
            autoComplete="off"
            value={token}
            aria-invalid={!!error}
            onChange={(e) => setToken(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && submit()}
          />
          {error ? (
            <FieldError>{error}</FieldError>
          ) : (
            <FieldDescription>
              Issued by the ground station admin.
            </FieldDescription>
          )}
        </Field>
        <DialogFooter>
          <Button onClick={submit} disabled={checking}>
            Sign in
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
