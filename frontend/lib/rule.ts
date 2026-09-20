import type { RuleDefinition } from "@/lib/types";

export function describeRule(definition: RuleDefinition): string {
  switch (definition.type) {
    case "threshold":
      return `${definition.true_label} if ${definition.field} ${definition.operator} ${definition.threshold}, else ${definition.false_label}`;
    case "interval":
      return definition.bands
        .map((band) => {
          const lower = band.min === null ? "(-∞" : `${band.min_inclusive ? "[" : "("}${band.min}`;
          const upper = band.max === null ? "∞)" : `${band.max}${band.max_inclusive ? "]" : ")"}`;
          return `${band.label}: ${lower}, ${upper}`;
        })
        .join(" · ");
    case "conjunction":
      return `${definition.true_label} if ${definition.conditions
        .map((c) => `${c.field} ${c.operator} ${c.threshold}`)
        .join(" AND ")}, else ${definition.false_label} (no evaluator yet)`;
  }
}
