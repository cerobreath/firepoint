import { useState } from "react"
import { createBrowserRouter, RouterProvider } from "react-router"

import { paths } from "@/config/paths"

import { AppLayout } from "./app-layout"

export const routes = [
  {
    path: paths.signIn.path,
    lazy: () =>
      import("./routes/sign-in").then((m) => ({ Component: m.default })),
  },
  {
    Component: AppLayout,
    children: [
      {
        path: paths.dashboard.path,
        lazy: () =>
          import("./routes/dashboard").then((m) => ({ Component: m.default })),
      },
      {
        path: paths.list.path,
        lazy: () =>
          import("./routes/list").then((m) => ({ Component: m.default })),
      },
      {
        path: paths.sensors.path,
        lazy: () =>
          import("./routes/sensors").then((m) => ({ Component: m.default })),
      },
      {
        path: paths.camera.path,
        lazy: () =>
          import("./routes/camera").then((m) => ({ Component: m.default })),
      },
      {
        path: paths.audit.path,
        lazy: () =>
          import("./routes/audit").then((m) => ({ Component: m.default })),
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
