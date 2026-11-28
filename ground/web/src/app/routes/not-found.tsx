import { Link } from "react-router"

import { Button } from "@/components/ui/button"
import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyTitle,
} from "@/components/ui/empty"
import { paths } from "@/config/paths"

export default function NotFoundRoute() {
  return (
    <Empty className="min-h-svh">
      <EmptyHeader>
        <EmptyTitle>Not found</EmptyTitle>
        <EmptyDescription>This page does not exist.</EmptyDescription>
      </EmptyHeader>
      <EmptyContent>
        <Button asChild>
          <Link to={paths.dashboard.getHref()}>Back to the queue</Link>
        </Button>
      </EmptyContent>
    </Empty>
  )
}
