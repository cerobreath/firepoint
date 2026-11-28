import { QueryClient } from "@tanstack/react-query"
import { render } from "@testing-library/react"
import type { ReactElement } from "react"
import { createMemoryRouter, RouterProvider } from "react-router"

import { AppProvider } from "@/app/provider"
import { routes } from "@/app/router"
import { setOperatorToken } from "@/lib/auth"

import { db } from "./mocks/handlers"

export const createTestQueryClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: { retry: false, staleTime: 0 },
      mutations: { retry: false },
    },
  })

export function renderWithProviders(ui: ReactElement) {
  return render(
    <AppProvider queryClient={createTestQueryClient()}>{ui}</AppProvider>
  )
}

export function renderApp(url = "/", { operator = false } = {}) {
  setOperatorToken(operator ? db.operatorToken : null)
  const router = createMemoryRouter(routes, { initialEntries: [url] })
  return {
    router,
    ...render(
      <AppProvider queryClient={createTestQueryClient()}>
        <RouterProvider router={router} />
      </AppProvider>
    ),
  }
}

export * from "@testing-library/react"
