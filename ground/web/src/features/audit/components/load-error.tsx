import type { ReactNode } from "react"

import { Alert } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

type LoadErrorProps = {
  children: ReactNode
  onRetry: () => void
  className?: string
}

export function LoadError({ children, onRetry, className }: LoadErrorProps) {
  return (
    <Alert
      className={cn(
        "flex w-auto flex-col items-start gap-3 rounded-none border-0 bg-transparent p-0 text-[15px] leading-5 text-text-1",
        className
      )}
    >
      <p>{children}</p>
      <Button
        type="button"
        variant="outline"
        size="sm"
        onClick={onRetry}
        className="rounded-xs border-hairline-strong bg-transparent text-sm font-normal text-text-1 dark:bg-transparent"
      >
        Try again
      </Button>
    </Alert>
  )
}
