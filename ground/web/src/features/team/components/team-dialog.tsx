import { UserRound } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import {
  Item,
  ItemContent,
  ItemDescription,
  ItemGroup,
  ItemMedia,
  ItemTitle,
} from "@/components/ui/item"
import { Separator } from "@/components/ui/separator"
import { team } from "@/config/team"

export function TeamDialog() {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button variant="ghost" size="sm">
          Team
        </Button>
      </DialogTrigger>
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{team.name}</DialogTitle>
          <DialogDescription>
            {team.event} · {team.challenge}
          </DialogDescription>
        </DialogHeader>
        <ItemGroup aria-label="Members">
          {team.members.map((m) => (
            <Item key={m.name} size="sm">
              <ItemMedia variant="icon">
                <UserRound />
              </ItemMedia>
              <ItemContent>
                <ItemTitle>{m.name}</ItemTitle>
                <ItemDescription>{m.background}</ItemDescription>
              </ItemContent>
              <Badge variant="secondary">{m.role}</Badge>
            </Item>
          ))}
        </ItemGroup>
        <Separator />
        <div className="flex flex-col gap-2">
          <ItemTitle>Track record</ItemTitle>
          <div className="flex flex-wrap gap-2" aria-label="Track record">
            {team.trackRecord.map((t) => (
              <Badge key={t} variant="outline">
                {t}
              </Badge>
            ))}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  )
}
