import { redirect } from "next/navigation";
import { PasswordChangeForm } from "@/components/PasswordChangeForm";
import { fetchCurrentUser } from "@/lib/auth-api";

export default async function PasswordChangePage() {
  const user = await fetchCurrentUser();
  if (!user) redirect("/login");
  if (!user.mfa_verified) redirect("/login/mfa");

  return (
    <div className="mx-auto max-w-sm space-y-6">
      <h1 className="text-2xl font-semibold">Change password</h1>
      {user.must_change_password && (
        <p className="text-sm text-muted-foreground">
          You signed in with a one-time password. Choose your own before you continue.
        </p>
      )}
      <PasswordChangeForm />
    </div>
  );
}
