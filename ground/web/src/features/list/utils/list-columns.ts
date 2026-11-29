import type { SortKey } from "./list-params"

export type ListColumnId =
  | "rank"
  | "crop"
  | "site"
  | "score"
  | "range"
  | "confidence"
  | "sensors"
  | "last_observed"
  | "position"
  | "status"

export type ListColumn = {
  id: ListColumnId
  label: string
  className: string
  align: "left" | "right"
  sortKey?: SortKey
}

export const LIST_COLUMNS: readonly ListColumn[] = [
  {
    id: "rank",
    label: "Rank",
    className: "w-12 pl-4",
    align: "right",
    sortKey: "rank",
  },
  { id: "crop", label: "Crop", className: "w-[60px] pl-4", align: "left" },
  { id: "site", label: "Site", className: "w-[284px] pl-4", align: "left" },
  {
    id: "score",
    label: "Score",
    className: "w-[72px]",
    align: "right",
    sortKey: "score",
  },
  {
    id: "range",
    label: "80% range",
    className: "w-[104px] pl-4",
    align: "right",
  },
  {
    id: "confidence",
    label: "Confidence",
    className: "w-[100px] pl-4",
    align: "right",
    sortKey: "confidence",
  },
  { id: "sensors", label: "Sensors", className: "w-24 pl-8", align: "left" },
  {
    id: "last_observed",
    label: "Last observed (UTC)",
    className: "w-[156px] pl-4",
    align: "right",
    sortKey: "last_observed",
  },
  {
    id: "position",
    label: "Position",
    className: "w-20 pl-3",
    align: "right",
  },
  { id: "status", label: "Status", className: "pl-6 pr-4", align: "left" },
]

export const visibleColumns = (showStatus: boolean) =>
  LIST_COLUMNS.filter((column) => showStatus || column.id !== "status")
