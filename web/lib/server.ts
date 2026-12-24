import "server-only";
import { cookies } from "next/headers";
import type { NextRequest } from "next/server";

export const API = process.env.AITP_API_URL ?? "http://localhost:8000";
export const IDENTITY = process.env.AITP_IDENTITY_URL ?? "http://localhost:8090";
export const COOKIE = "aitp_token";

/** Browsers send these headers on every write; a page on another site cannot forge them. */
export function sameSite(request: NextRequest): boolean {
  const site = request.headers.get("sec-fetch-site");
  if (site) return site === "same-origin";
  const origin = request.headers.get("origin");
  return origin !== null && new URL(origin).host === request.headers.get("host");
}

/** The access token stays in an httpOnly cookie. Browser code never sees it. */
export async function saveToken(token: string, seconds: number) {
  (await cookies()).set(COOKIE, token, {
    httpOnly: true,
    sameSite: "strict",
    secure: process.env.COOKIE_SECURE === "true",
    path: "/",
    maxAge: seconds,
  });
}

export async function requestToken(persona: string, code?: string) {
  const form = new URLSearchParams({ grant_type: "urn:aitp:demo-persona", persona });
  if (code) form.set("code", code);
  return fetch(`${IDENTITY}/token`, { method: "POST", body: form, cache: "no-store" });
}

export function refuse(status: number, code: string, message: string) {
  return Response.json({ code, message, details: {} }, { status });
}
