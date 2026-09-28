"use client";

import { useActionState } from "react";
import { verifyCodeAction } from "@/app/login/actions";
import { Button } from "@/components/ui/button";
import { fieldClassName } from "@/lib/utils";

export function CodeForm() {
  const [state, formAction, isPending] = useActionState(verifyCodeAction, null);

  return (
    <form action={formAction} className="space-y-4">
      <label className="block space-y-1.5">
        <span className="text-sm font-medium">6-digit code</span>
        <input
          name="code"
          inputMode="numeric"
          autoComplete="one-time-code"
          required
          autoFocus
          className={fieldClassName}
        />
      </label>
      {state && (
        <p role="alert" className="text-sm text-destructive">
          {state.error}
        </p>
      )}
      <Button type="submit" disabled={isPending}>
        {isPending ? "Checking…" : "Continue"}
      </Button>
    </form>
  );
}
