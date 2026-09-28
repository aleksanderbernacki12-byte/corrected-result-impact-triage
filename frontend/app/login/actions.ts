"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { changePassword, fetchCurrentUser, login, logout, verifyCode } from "@/lib/auth-api";
import { clearSessionCookie, setSessionCookie } from "@/lib/session";

export type FormState = { error: string } | null;

// The root layout shows who is signed in; without this, the header keeps its
// signed-out (or signed-in) state after the redirect until a full reload.
function refreshSignedInState(): void {
  revalidatePath("/", "layout");
}

export async function loginAction(_previous: FormState, formData: FormData): Promise<FormState> {
  const email = formData.get("email");
  const password = formData.get("password");
  if (typeof email !== "string" || typeof password !== "string" || !email || !password) {
    return { error: "Enter your email and password." };
  }

  const result = await login(email, password);
  if (!result) return { error: "Invalid email or password." };

  await setSessionCookie(result.token);
  redirect("/login/mfa");
}

export async function verifyCodeAction(_previous: FormState, formData: FormData): Promise<FormState> {
  const code = formData.get("code");
  const digits = typeof code === "string" ? code.replace(/\s/g, "") : "";
  if (!/^\d{6}$/.test(digits)) return { error: "Enter the 6-digit code from your authenticator app." };

  const check = await verifyCode(digits);
  if (check === "invalid") return { error: "That code did not work. Wait for the next code and try again." };
  if (check === "locked") return { error: "Too many attempts. Try again in 15 minutes." };

  const user = await fetchCurrentUser();
  refreshSignedInState();
  redirect(user?.must_change_password ? "/login/password" : "/");
}

export async function changePasswordAction(_previous: FormState, formData: FormData): Promise<FormState> {
  const current = formData.get("currentPassword");
  const next = formData.get("newPassword");
  const confirm = formData.get("confirmPassword");
  if (typeof current !== "string" || typeof next !== "string" || typeof confirm !== "string" || !current || !next) {
    return { error: "Fill in every field." };
  }
  if (next !== confirm) return { error: "The two new passwords are not the same." };

  const problem = await changePassword(current, next);
  if (problem) return { error: problem };
  refreshSignedInState();
  redirect("/");
}

export async function logoutAction(): Promise<void> {
  await logout();
  await clearSessionCookie();
  refreshSignedInState();
  redirect("/login");
}
