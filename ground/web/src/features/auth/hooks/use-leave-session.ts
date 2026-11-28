import { useQueryClient } from "@tanstack/react-query"
import { useLocation, useNavigate } from "react-router"

import { paths } from "@/config/paths"
import { useWhoami } from "@/lib/api/auth/get-whoami"
import { useSignOut } from "@/lib/api/auth/sign-out"
import { setOperatorToken } from "@/lib/auth"
import { assignLocation } from "@/lib/navigation"

export function useLeaveSession() {
  const whoami = useWhoami()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const location = useLocation()
  const signOut = useSignOut()
  const viaEntra = whoami.data?.via === "entra"

  const dropLocalSession = (returnTo: string | null) => {
    setOperatorToken(null)
    queryClient.clear()
    navigate(paths.signIn.getHref(returnTo), { replace: true })
  }

  const leave = () => {
    if (!viaEntra) {
      dropLocalSession(null)
      return
    }
    signOut.mutate(undefined, {
      onSuccess: ({ logout_url }) => {
        setOperatorToken(null)
        assignLocation(logout_url)
      },
    })
  }

  const switchAccount = async () => {
    const here = `${location.pathname}${location.search}`
    if (viaEntra) await signOut.mutateAsync()
    dropLocalSession(here)
  }

  return { leave, switchAccount, pending: signOut.isPending }
}
