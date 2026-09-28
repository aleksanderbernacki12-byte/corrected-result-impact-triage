"use client";

import { useActionState } from "react";
import { changePasswordAction } from "@/app/login/actions";
import { Button } from "@/components/ui/button";
import { fieldClassName } from "@/lib/utils";

export function PasswordChangeForm() {
  const [state, formAction, isPending] = useActionState(changePasswordAction, null);

  return (
    <form action={formAction} className="space-y-4">
      <label className="block space-y-1.5">
        <span className="text-sm font-medium">Current password</span>
        <input type="password" name="currentPassword" autoComplete="current-password" required className={fieldClassName} />
      </label>
      <label className="block space-y-1.5">
        <span className="text-sm font-medium">New password (at least 12 characters)</span>
        <input type="password" name="newPassword" autoComplete="new-password" minLength={12} required className={fieldClassName} />
      </label>
      <label className="block space-y-1.5">
        <span className="text-sm font-medium">New password again</span>
        <input type="password" name="confirmPassword" autoComplete="new-password" minLength={12} required className={fieldClassName} />
      </label>
      {state && (
        <p role="alert" className="text-sm text-destructive">
          {state.error}
        </p>
      )}
      <Button type="submit" disabled={isPending}>
        {isPending ? "Saving…" : "Change password"}
      </Button>
    </form>
  );
}
