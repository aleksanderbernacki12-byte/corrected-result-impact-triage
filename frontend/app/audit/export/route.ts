import { NextRequest } from "next/server";
import { API_BASE_URL, auditFilterParams, redirectIfSignedOut } from "@/lib/api";
import { backendAuthHeaders } from "@/lib/session";

export async function GET(request: NextRequest) {
  const filters = auditFilterParams({
    action: request.nextUrl.searchParams.get("action") ?? undefined,
    actorEmail: request.nextUrl.searchParams.get("actor_email") ?? undefined,
  });

  const upstream = await fetch(`${API_BASE_URL}/api/audit/export?${filters}`, {
    headers: await backendAuthHeaders(),
    cache: "no-store",
  });
  await redirectIfSignedOut(upstream);

  if (!upstream.ok) {
    return new Response(await upstream.text(), { status: upstream.status });
  }

  return new Response(upstream.body, {
    status: 200,
    headers: {
      "Content-Type": "text/csv",
      "Content-Disposition": upstream.headers.get("Content-Disposition") ?? "attachment",
    },
  });
}
