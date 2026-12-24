import { IDENTITY, refuse } from "@/lib/server";

/** Stands in for the authenticator app on the person's phone. Demonstration only. */
export async function GET(_: Request, { params }: { params: Promise<{ persona: string }> }) {
  const { persona } = await params;
  const response = await fetch(`${IDENTITY}/simulated-authenticator/${encodeURIComponent(persona)}`, {
    cache: "no-store",
  });
  return response.ok ? Response.json(await response.json()) : refuse(404, "not_found", "No such person.");
}
