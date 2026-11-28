import { Outlet } from "react-router"

import { AccountMenu } from "@/features/auth/components/account-menu"
import { RequireAuth } from "@/features/auth/components/require-auth"
import { GlobalBar } from "@/features/shell/components/global-bar"

export function AppLayout() {
  return (
    <RequireAuth>
      <div className="flex h-svh flex-col bg-surface-0 text-text-1">
        <GlobalBar account={<AccountMenu />} />
        <main className="min-h-0 flex-1">
          <Outlet />
        </main>
      </div>
    </RequireAuth>
  )
}
