import { useQueryClient } from "@tanstack/react-query"
import { type ReactNode, useEffect } from "react"
import { Navigate, useLocation } from "react-router"

import { Button } from "@/components/ui/button"
import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyTitle,
} from "@/components/ui/empty"
import { Spinner } from "@/components/ui/spinner"
import { paths } from "@/config/paths"
import { useWhoami } from "@/lib/api/auth/get-whoami"
import { authKeys } from "@/lib/api/auth/keys"
import { isUnauthorized } from "@/lib/api-error"
import { onUnauthorized } from "@/lib/auth"

export function RequireAuth({ children }: { children: ReactNode }) {
  const whoami = useWhoami()
  const location = useLocation()
  const queryClient = useQueryClient()

  useEffect(
    () =>
      onUnauthorized(() =>
        queryClient.invalidateQueries({
          queryKey: authKeys.whoamiRoot,
          predicate: (query) => query.state.status === "success",
        })
      ),
    [queryClient]
  )

  if (whoami.isPending)
    return (
      <div className="flex h-svh items-center justify-center bg-background">
        <Spinner aria-label="Checking your session" />
      </div>
    )

  if (isUnauthorized(whoami.error))
    return (
      <Navigate
        replace
        to={paths.signIn.getHref(`${location.pathname}${location.search}`)}
      />
    )

  if (whoami.isError && !whoami.data)
    return (
      <Empty className="min-h-svh">
        <EmptyHeader>
          <EmptyTitle>Ground station unreachable</EmptyTitle>
          <EmptyDescription>
            Your session could not be checked. Try again in a moment.
          </EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button onClick={() => whoami.refetch()}>Try again</Button>
        </EmptyContent>
      </Empty>
    )

  return children
}
