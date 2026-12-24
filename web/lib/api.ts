"use client";

import useSWR, { type SWRConfiguration } from "swr";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly fields: { field: string; problem: string }[] = [],
  ) {
    super(message);
  }
}

async function read<T>(response: Response): Promise<T> {
  if (response.status === 401 && window.location.pathname !== "/signin") {
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- a full reload also clears cached data
    window.location.assign(`/signin?next=${encodeURIComponent(window.location.pathname)}`);
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(
      response.status, body?.code ?? "unexpected", body?.message ?? "Something went wrong.", body?.details?.fields,
    );
  }
  return body as T;
}

export const get = <T,>(path: string) => fetch(`/api/bff${path}`).then((r) => read<T>(r));

export interface Send { body?: unknown; form?: FormData; key?: string }

export function post<T>(path: string, { body, form, key }: Send = {}): Promise<T> {
  const headers: Record<string, string> = { "idempotency-key": key ?? crypto.randomUUID() };
  if (!form) headers["content-type"] = "application/json";
  return fetch(`/api/bff${path}`, { method: "POST", headers, body: form ?? JSON.stringify(body ?? {}) }).then((r) =>
    read<T>(r),
  );
}

/** Reads from the platform. Pass null to wait. */
export function useApi<T>(path: string | null, options?: SWRConfiguration<T, ApiError>) {
  return useSWR<T, ApiError>(path, get<T>, { revalidateOnFocus: true, keepPreviousData: true, ...options });
}
