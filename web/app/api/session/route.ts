import { cookies } from "next/headers";
import type { NextRequest } from "next/server";
import { COOKIE, IDENTITY, refuse, requestToken, sameSite, saveToken } from "@/lib/server";

/** People who can be chosen on the demonstration sign-in page. */
export async function GET() {
  try {
    const response = await fetch(`${IDENTITY}/personas`, { cache: "no-store" });
    return Response.json(await response.json());
  } catch {
    return refuse(503, "identity_unavailable", "The identity service is not answering. Check that it is running.");
  }
}

export async function POST(request: NextRequest) {
  if (!sameSite(request)) return refuse(403, "cross_site", "This request came from another site.");
  const { persona, code } = (await request.json()) as { persona?: string; code?: string };
  if (!persona) return refuse(422, "invalid_request", "Choose who to sign in as.");
  const response = await requestToken(persona, code);
  if (!response.ok) {
    return refuse(401, "invalid_code", code ? "That code is not right. Enter the current one." : "Sign-in failed.");
  }
  const { access_token, expires_in } = (await response.json()) as { access_token: string; expires_in: number };
  await saveToken(access_token, expires_in);
  return Response.json({ ok: true });
}

export async function DELETE(request: NextRequest) {
  if (!sameSite(request)) return refuse(403, "cross_site", "This request came from another site.");
  (await cookies()).delete(COOKIE);
  return Response.json({ ok: true });
}
