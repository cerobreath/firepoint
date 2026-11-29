import { Outlet } from "react-router"

import { AccountMenu } from "@/features/auth/components/account-menu"
import { RequireAuth } from "@/features/auth/components/require-auth"
import { NotificationBanners } from "@/features/notifications/components/notification-banners"
import { NotificationCenter } from "@/features/notifications/components/notification-center"
import { NotificationToaster } from "@/features/notifications/components/notification-toaster"
import { GlobalBar } from "@/features/shell/components/global-bar"

export function AppLayout() {
  return (
    <RequireAuth>
      <div className="flex h-svh flex-col bg-surface-0 text-text-1">
        <GlobalBar
          account={(nameClassName) => (
            <AccountMenu nameClassName={nameClassName} />
          )}
          notifications={<NotificationCenter />}
        />
        <NotificationBanners />
        <main className="min-h-0 flex-1">
          <Outlet />
        </main>
        <NotificationToaster />
      </div>
    </RequireAuth>
  )
}
