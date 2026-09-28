import "server-only";

import { cookies, headers } from "next/headers";
import { SESSION_COOKIE } from "@/lib/sessionCookie";

// The backend decides when a session ends (30 idle minutes, 12 hours at
// most); the cookie only has to outlive that.
const SESSION_COOKIE_MAX_AGE_SECONDS = 12 * 60 * 60;

export async function sessionToken(): Promise<string | undefined> {
  return (await cookies()).get(SESSION_COOKIE)?.value;
}

export async function setSessionCookie(token: string): Promise<void> {
  (await cookies()).set(SESSION_COOKIE, token, {
    httpOnly: true,
    secure: process.env.SESSION_COOKIE_SECURE !== "false",
    sameSite: "lax",
    path: "/",
    maxAge: SESSION_COOKIE_MAX_AGE_SECONDS,
  });
}

export async function clearSessionCookie(): Promise<void> {
  (await cookies()).delete(SESSION_COOKIE);
}

export async function backendAuthHeaders(): Promise<Record<string, string>> {
  const token = await sessionToken();
  const forwardedFor = (await headers()).get("x-forwarded-for");
  return {
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(forwardedFor ? { "X-Forwarded-For": forwardedFor } : {}),
  };
}
