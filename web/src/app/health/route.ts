/** Liveness of the web container (used by the Docker healthcheck). Does not call the API. */
export const dynamic = "force-dynamic";

export function GET() {
  return Response.json({ status: "ok" }, { headers: { "cache-control": "no-store" } });
}
