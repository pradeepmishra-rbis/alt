import { cookies } from "next/headers";
import type { NextRequest } from "next/server";
import { API, COOKIE, refuse, sameSite } from "@/lib/server";

const PASS_ON = ["content-type", "idempotency-key", "x-correlation-id"];
const PASS_BACK = ["content-type", "content-disposition", "x-correlation-id", "retry-after"];

/** Adds the caller's token and forwards to the platform API. It makes no decisions of its own. */
async function forward(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  if (request.method !== "GET" && !sameSite(request)) {
    return refuse(403, "cross_site", "This request came from another site.");
  }
  const token = (await cookies()).get(COOKIE)?.value;
  if (!token) return refuse(401, "unauthorized", "Sign in to continue.");
  const path = (await params).path.map(encodeURIComponent).join("/");
  const headers = new Headers({ authorization: `Bearer ${token}` });
  for (const name of PASS_ON) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  try {
    const response = await fetch(`${API}/api/v1/${path}${request.nextUrl.search}`, {
      method: request.method,
      headers,
      body: request.method === "GET" ? undefined : await request.arrayBuffer(),
      cache: "no-store",
    });
    const back = new Headers({ "cache-control": "no-store", "x-content-type-options": "nosniff" });
    for (const name of PASS_BACK) {
      const value = response.headers.get(name);
      if (value) back.set(name, value);
    }
    return new Response(response.body, { status: response.status, headers: back });
  } catch {
    return refuse(503, "platform_unavailable", "The platform is not answering. Check that the API is running.");
  }
}

export { forward as GET, forward as POST };
