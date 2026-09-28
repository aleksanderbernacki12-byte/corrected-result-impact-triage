export { cn } from "cn"

// The API stores and returns UTC datetimes without an offset. `new Date()`
// would read those as the rendering host's local time, so an audit timestamp
// would silently depend on where the server runs - pin them to UTC and say so.
export function formatUtcTimestamp(isoTimestamp: string): string {
  const hasOffset = /(Z|[+-]\d{2}:?\d{2})$/.test(isoTimestamp)
  const date = new Date(hasOffset ? isoTimestamp : `${isoTimestamp}Z`)
  return `${date.toISOString().slice(0, 19).replace("T", " ")} UTC`
}

export const fieldClassName =
  "block w-full rounded-lg border border-input bg-transparent px-2.5 py-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
