import { Link } from "react-router"

import signInWithMicrosoft from "@/assets/sign-in/sign-in-with-microsoft.svg"
import { Button } from "@/components/ui/button"

import { loginUrl } from "../utils/login-url"

export function MicrosoftSignInButton({ returnTo }: { returnTo: string }) {
  return (
    <Button
      asChild
      variant="ghost"
      className="h-[41px] w-[215px] rounded-none border-0 p-0 hover:bg-transparent hover:brightness-125 focus-visible:ring-2 focus-visible:ring-ops-text focus-visible:ring-offset-2 focus-visible:ring-offset-ops-ground"
    >
      <Link reloadDocument to={loginUrl(returnTo)}>
        <img
          src={signInWithMicrosoft}
          alt="Sign in with Microsoft"
          width={215}
          height={41}
        />
      </Link>
    </Button>
  )
}
