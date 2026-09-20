import { NextRequest } from "next/server";

// Proxies the backend's CSV export so the browser never talks to the
// FastAPI server directly (same reasoning as lib/api.ts being server-only).
const API_BASE_URL = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";

export async function GET(request: NextRequest, { params }: { params: Promise<{ incidentId: string }> }) {
  const { incidentId } = await params;
  const status = request.nextUrl.searchParams.get("status");
  const query = status ? `?status=${status}` : "";

  const upstream = await fetch(`${API_BASE_URL}/api/incidents/${encodeURIComponent(incidentId)}/results/export${query}`);

  if (!upstream.ok) {
    return new Response(await upstream.text(), { status: upstream.status });
  }

  return new Response(upstream.body, {
    status: upstream.status,
    headers: {
      "Content-Type": upstream.headers.get("Content-Type") ?? "text/csv",
      "Content-Disposition": upstream.headers.get("Content-Disposition") ?? "attachment",
    },
  });
}
