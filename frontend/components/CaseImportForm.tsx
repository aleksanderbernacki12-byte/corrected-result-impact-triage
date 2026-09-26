"use client";

import { startTransition, useActionState } from "react";
import { importCases } from "@/app/actions";
import { ImportResult } from "@/components/ImportResult";
import { Button } from "@/components/ui/button";
import { IMPORT_TIMEZONES } from "@/lib/importTimezones";

const fieldClassName =
  "block w-full rounded-lg border border-input bg-transparent px-2.5 py-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50";

export function CaseImportForm({ incidentId }: { incidentId: string }) {
  const [result, formAction, isPending] = useActionState(importCases, null);

  return (
    <div className="space-y-6">
      <form
        // Submitting via onSubmit rather than action={...}: React resets a
        // form after an action completes, which would clear the chosen file
        // and zone on every rejection - exactly when the user wants to fix
        // the file and resubmit with the same settings.
        onSubmit={(event) => {
          event.preventDefault();
          const formData = new FormData(event.currentTarget);
          startTransition(() => formAction(formData));
        }}
        className="max-w-xl space-y-4"
      >
        <input type="hidden" name="incidentId" value={incidentId} />
        <label className="block space-y-1.5">
          <span className="text-sm font-medium">Case CSV</span>
          <input type="file" name="file" accept=".csv,text/csv" required className={fieldClassName} />
        </label>
        <label className="block space-y-1.5">
          <span className="text-sm font-medium">Timestamps without a UTC offset are in</span>
          <select name="timezone" defaultValue="" className={fieldClassName}>
            <option value="">— Timestamps include a UTC offset —</option>
            {IMPORT_TIMEZONES.map((zone) => (
              <option key={zone} value={zone}>
                {zone}
              </option>
            ))}
          </select>
        </label>
        <Button type="submit" disabled={isPending}>
          {isPending ? "Importing…" : "Import cases"}
        </Button>
      </form>
      {result && <ImportResult incidentId={incidentId} result={result} />}
    </div>
  );
}
