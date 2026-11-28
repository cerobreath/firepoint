import { Protocol } from "pmtiles"

type AddProtocol = (name: string, loader: Protocol["tile"]) => void

let registered = false

export const registerPmtilesProtocol = (addProtocol: AddProtocol) => {
  if (registered) return
  addProtocol("pmtiles", new Protocol().tile)
  registered = true
}
