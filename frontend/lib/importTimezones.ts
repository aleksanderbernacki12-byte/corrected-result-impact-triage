// Zones offered for CSV timestamps that carry no UTC offset. The backend
// accepts any IANA zone; this list is what the form offers and what the
// Server Action lets through.
export const IMPORT_TIMEZONES = [
  "Europe/Stockholm",
  "Europe/Oslo",
  "Europe/Copenhagen",
  "Europe/Helsinki",
  "Europe/London",
  "UTC",
] as const;

export type ImportTimezone = (typeof IMPORT_TIMEZONES)[number];

export function isImportTimezone(value: string): value is ImportTimezone {
  return (IMPORT_TIMEZONES as readonly string[]).includes(value);
}
