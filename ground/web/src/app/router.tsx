import { useState } from "react"
import { createBrowserRouter, RouterProvider } from "react-router"

import { paths } from "@/config/paths"

export const routes = [
  {
    path: paths.dashboard.path,
    lazy: () =>
      import("./routes/dashboard").then((m) => ({ Component: m.default })),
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
