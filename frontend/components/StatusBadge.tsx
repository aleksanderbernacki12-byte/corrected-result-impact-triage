import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { MaterialityStatus } from "@/lib/types";

// PROJECT_CONTEXT.md section 25: never label IMMATERIAL as "safe patient" or
// "no clinical impact" - these labels stay close to the formal status names
// themselves rather than implying a clinical verdict.
const STYLES: Record<MaterialityStatus, string> = {
  MATERIAL: "border-transparent bg-red-600 text-white dark:bg-red-500",
  IMMATERIAL: "border-transparent bg-emerald-600 text-white dark:bg-emerald-500",
  INDETERMINATE: "border-transparent bg-amber-500 text-white dark:bg-amber-500",
  NON_REPLAYABLE: "border-transparent bg-slate-500 text-white dark:bg-slate-500",
};

export function StatusBadge({ status, className }: { status: MaterialityStatus; className?: string }) {
  return <Badge className={cn(STYLES[status], className)}>{status}</Badge>;
}
