import { redirect } from "next/navigation";
import { LoginForm } from "@/components/LoginForm";
import { fetchCurrentUser } from "@/lib/auth-api";

export default async function LoginPage() {
  const user = await fetchCurrentUser();
  if (user?.mfa_verified) redirect(user.must_change_password ? "/login/password" : "/");

  return (
    <div className="mx-auto max-w-sm space-y-6">
      <h1 className="text-2xl font-semibold">Sign in</h1>
      <LoginForm />
    </div>
  );
}
