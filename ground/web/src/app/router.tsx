import { useState } from "react"
import { createBrowserRouter, Outlet, RouterProvider } from "react-router"

import { paths } from "@/config/paths"
import { RequireAuth } from "@/features/auth/components/require-auth"

function ProtectedLayout() {
  return (
    <RequireAuth>
      <Outlet />
    </RequireAuth>
  )
}

export const routes = [
  {
    path: paths.signIn.path,
    lazy: () =>
      import("./routes/sign-in").then((m) => ({ Component: m.default })),
  },
  {
    Component: ProtectedLayout,
    children: [
      {
        path: paths.dashboard.path,
        lazy: () =>
          import("./routes/dashboard").then((m) => ({ Component: m.default })),
      },
    ],
  },
  {
    path: "*",
    lazy: () =>
      import("./routes/not-found").then((m) => ({ Component: m.default })),
  },
]

export function AppRouter() {
  const [router] = useState(() => createBrowserRouter(routes))
  return <RouterProvider router={router} />
}
