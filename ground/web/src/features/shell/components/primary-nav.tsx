import { NavLink } from "react-router"

import { paths } from "@/config/paths"
import { cn } from "@/lib/utils"

const NAV_ITEMS = [
  { label: "Map", to: paths.dashboard.path, end: true },
  { label: "List", to: paths.list.path, end: false },
  { label: "Sensors", to: paths.sensors.path, end: false },
  { label: "Audit log", to: paths.audit.path, end: false },
]

export function PrimaryNav() {
  return (
    <nav
      aria-label="Primary"
      className="flex h-12 shrink-0 items-stretch gap-6"
    >
      {NAV_ITEMS.map((item) => (
        <NavLink
          key={item.to}
          to={item.to}
          end={item.end}
          className={({ isActive }) =>
            cn(
              "flex items-center border-y-2 border-transparent text-[15px] whitespace-nowrap transition-colors duration-[110ms] outline-none focus-visible:text-text-1 focus-visible:underline",
              isActive
                ? "border-b-primary text-text-1"
                : "text-text-2 hover:text-text-1"
            )
          }
        >
          {item.label}
        </NavLink>
      ))}
    </nav>
  )
}
