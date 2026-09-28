import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import type { MaterialityStatus } from "@/lib/types";

// Gate 31 section 6: explicit language about what a status does and does
// not mean, next to the verdict itself - never "safe patient" or "no
// clinical impact" (PROJECT_CONTEXT.md section 25, already enforced in
// StatusBadge's own labels; this is the longer-form explanation).
const EXPLANATIONS: Record<MaterialityStatus, string> = {
  IMMATERIAL:
    "IMMATERIAL means the classification is invariant under the modeled correction and the historical decision rule that applied at the time. It does not mean the result was clinically safe, and it is not a clinical judgment.",
  MATERIAL:
    "MATERIAL means the modeled correction would have changed the historical classification. It flags the case for review - it is not itself a clinical judgment about the patient.",
  INDETERMINATE:
    "INDETERMINATE means this engine cannot yet evaluate this case's rule/correction combination. It is not a materiality verdict either way and requires manual review.",
  NON_REPLAYABLE:
    "NON_REPLAYABLE means the historical decision cannot be faithfully reconstructed (for example a missing rule, a unit mismatch, a rule version that wasn't in effect at the time, or a censored original value such as <2.0). No materiality verdict is being made.",
};

export function SafetyNotice({ status }: { status?: MaterialityStatus }) {
  return (
    <Alert>
      <AlertTitle>Retrospective analysis only — no clinical recommendation</AlertTitle>
      <AlertDescription>
        {status
          ? EXPLANATIONS[status]
          : "This tool retrospectively classifies whether a documented correction could change a historical decision. It does not make or imply a clinical judgment."}
      </AlertDescription>
    </Alert>
  );
}
