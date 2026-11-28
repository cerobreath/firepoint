import { z } from "zod"

const createEnv = () => {
  const schema = z.object({
    API_URL: z.string().default(""),
  })

  const raw = Object.entries(import.meta.env).reduce<Record<string, string>>(
    (acc, [key, value]) => {
      if (key.startsWith("VITE_APP_")) {
        acc[key.replace("VITE_APP_", "")] = String(value)
      }
      return acc
    },
    {}
  )

  const parsed = schema.safeParse(raw)
  if (!parsed.success) {
    throw new Error(
      `Invalid env provided:\n${Object.entries(
        z.flattenError(parsed.error).fieldErrors
      )
        .map(([k, v]) => `- ${k}: ${v}`)
        .join("\n")}`
    )
  }
  return parsed.data
}

export const env = createEnv()
