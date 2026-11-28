import { type QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { type ReactNode, useState } from "react"

import { ThemeProvider } from "@/components/theme-provider"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { DEFAULT_COLOR_SCHEME } from "@/hooks/use-app-theme"
import { LiveStreamProvider } from "@/lib/live-stream"
import { MotionProvider } from "@/lib/motion-provider"
import { createQueryClient } from "@/lib/react-query"
import { THEME_STORAGE_KEY } from "@/lib/theme-bootstrap"

export function AppProvider({
  children,
  queryClient,
}: {
  children: ReactNode
  queryClient?: QueryClient
}) {
  const [client] = useState(() => queryClient ?? createQueryClient())
  return (
    <ThemeProvider
      defaultTheme={DEFAULT_COLOR_SCHEME}
      storageKey={THEME_STORAGE_KEY}
    >
      <QueryClientProvider client={client}>
        <MotionProvider>
          <TooltipProvider>
            <LiveStreamProvider>{children}</LiveStreamProvider>
            <Toaster position="bottom-right" />
          </TooltipProvider>
        </MotionProvider>
      </QueryClientProvider>
    </ThemeProvider>
  )
}
