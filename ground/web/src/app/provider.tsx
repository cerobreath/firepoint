import {
  QueryClient,
  QueryClientProvider,
  useQueryClient,
} from "@tanstack/react-query"
import {
  createContext,
  type ReactNode,
  useContext,
  useEffect,
  useState,
} from "react"
import { toast } from "sonner"

import { ThemeProvider } from "@/components/theme-provider"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { DEFAULT_COLOR_SCHEME, THEME_STORAGE_KEY } from "@/hooks/use-app-theme"
import { useOperatorToken } from "@/lib/auth"
import { openEventStream, type StreamEvent } from "@/lib/event-stream"
import { MotionProvider } from "@/lib/motion-provider"
import { queryConfig } from "@/lib/react-query"

type LiveState = "connecting" | "live" | "reconnecting"
const LiveContext = createContext<LiveState>("connecting")
export const useLiveState = () => useContext(LiveContext)

const STALE: Record<StreamEvent, string[][]> = {
  "evidence.ingested": [["stats"], ["devices"]],
  "candidate.updated": [["candidates"], ["candidate"], ["stats"]],
  "candidate.reviewed": [["candidates"], ["candidate"], ["stats"]],
  "surface.updated": [["surface"]],
  "mc.updated": [["candidates"], ["candidate"]],
}

function LiveSync({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const token = useOperatorToken()
  const [state, setState] = useState<LiveState>("connecting")

  useEffect(() => {
    const pending = new Map<string, string[]>()
    let timer: ReturnType<typeof setTimeout> | undefined
    const flush = () => {
      pending.forEach((key) => queryClient.invalidateQueries({ queryKey: key }))
      pending.clear()
    }
    const close = openEventStream({
      onOpen: () => {
        setState("live")
        queryClient.invalidateQueries()
      },
      onError: () => setState("reconnecting"),
      onEvent: (event, data) => {
        if (event === "evidence.ingested" && data.sensor === "thermal-ground") {
          toast.warning("Thermal anomaly", {
            description: `from ${String(data.source ?? "").replace("device:", "")}`,
          })
        }
        STALE[event].forEach((k) => pending.set(k.join("|"), k))
        clearTimeout(timer)
        timer = setTimeout(flush, 300)
      },
    })
    return () => {
      clearTimeout(timer)
      close()
    }
  }, [queryClient, token])

  return <LiveContext.Provider value={state}>{children}</LiveContext.Provider>
}

export function AppProvider({
  children,
  queryClient,
}: {
  children: ReactNode
  queryClient?: QueryClient
}) {
  const [client] = useState(
    () => queryClient ?? new QueryClient({ defaultOptions: queryConfig })
  )
  return (
    <ThemeProvider
      defaultTheme={DEFAULT_COLOR_SCHEME}
      storageKey={THEME_STORAGE_KEY}
    >
      <QueryClientProvider client={client}>
        <MotionProvider>
          <TooltipProvider>
            <LiveSync>{children}</LiveSync>
            <Toaster position="bottom-right" />
          </TooltipProvider>
        </MotionProvider>
      </QueryClientProvider>
    </ThemeProvider>
  )
}
