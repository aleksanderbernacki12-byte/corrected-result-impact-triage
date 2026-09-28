import "server-only";

import { redirect } from "next/navigation";
import { API_BASE_URL } from "@/lib/api";
import { backendAuthHeaders, sessionToken } from "@/lib/session";
import type { CurrentUser, Enrollment, LoginResponse } from "@/lib/types";

// Unlike apiFetch, these return the expected failures (wrong password,
// wrong code) to the caller instead of throwing or redirecting.
async function authFetch(path: string, init?: RequestInit): Promise<Response> {
  return fetch(`${API_BASE_URL}/api/auth${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(await backendAuthHeaders()), ...init?.headers },
    cache: "no-store",
  });
}

export async function login(email: string, password: string): Promise<LoginResponse | null> {
  const response = await authFetch("/login", { method: "POST", body: JSON.stringify({ email, password }) });
  if (response.status === 401 || response.status === 422) return null;
  if (!response.ok) throw new Error(`Sign-in failed (HTTP ${response.status})`);
  return (await response.json()) as LoginResponse;
}

export async function fetchCurrentUser(): Promise<CurrentUser | null> {
  if (!(await sessionToken())) return null;
  const response = await authFetch("/me");
  if (response.status === 401) return null;
  if (!response.ok) throw new Error(`Could not load the signed-in user (HTTP ${response.status})`);
  return (await response.json()) as CurrentUser;
}

export async function beginEnrollment(): Promise<Enrollment> {
  const response = await authFetch("/mfa/enroll", { method: "POST" });
  if (response.status === 401) redirect("/login");
  if (!response.ok) throw new Error(`Could not start two-factor setup (HTTP ${response.status})`);
  return (await response.json()) as Enrollment;
}

export type CodeCheck = "ok" | "invalid" | "locked";

export async function verifyCode(code: string): Promise<CodeCheck> {
  const response = await authFetch("/mfa", { method: "POST", body: JSON.stringify({ code }) });
  if (response.status === 401) redirect("/login");
  if (response.status === 422) return "invalid";
  if (response.status === 429) return "locked";
  if (!response.ok) throw new Error(`Could not check the code (HTTP ${response.status})`);
  return "ok";
}

export async function changePassword(currentPassword: string, newPassword: string): Promise<string | null> {
  const response = await authFetch("/password", {
    method: "POST",
    body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
  });
  if (response.status === 401) redirect("/login");
  if (response.status === 422) {
    const payload = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    return typeof payload?.detail === "string" ? payload.detail : "The new password was not accepted.";
  }
  if (!response.ok) throw new Error(`Could not change the password (HTTP ${response.status})`);
  return null;
}

export async function logout(): Promise<void> {
  await authFetch("/logout", { method: "POST" });
}
