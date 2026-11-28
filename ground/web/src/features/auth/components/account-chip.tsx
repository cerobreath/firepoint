import { useQueryClient } from "@tanstack/react-query"
import { useNavigate } from "react-router"

import { Button } from "@/components/ui/button"
import { paths } from "@/config/paths"
import { useWhoami } from "@/lib/api/auth/get-whoami"
import { useSignOut } from "@/lib/api/auth/sign-out"
import { setOperatorToken } from "@/lib/auth"
import { assignLocation } from "@/lib/navigation"

export function AccountChip() {
  const whoami = useWhoami()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const signOut = useSignOut({
    mutationConfig: {
      onSuccess: ({ logout_url }) => {
        setOperatorToken(null)
        assignLocation(logout_url)
      },
    },
  })

  if (!whoami.data) return null
  const { name, email, via } = whoami.data

  const leave = () => {
    if (via === "entra") {
      signOut.mutate()
      return
    }
    setOperatorToken(null)
    queryClient.clear()
    navigate(paths.signIn.getHref(), { replace: true })
  }

  return (
    <div className="flex items-center gap-2">
      <span
        className="hidden max-w-40 truncate text-sm text-muted-foreground sm:inline"
        title={email ?? undefined}
      >
        {name}
      </span>
      <Button
        variant="outline"
        size="sm"
        onClick={leave}
        disabled={signOut.isPending}
      >
        Sign out
      </Button>
    </div>
  )
}
