/**
 * One way for the Next.js server (the BFF) to call any of our services.
 *
 * - Every call has a timeout, so a slow service can't hang the page.
 * - Retries happen only when asked for (idempotent calls) and only when the service was
 *   unavailable; every attempt carries the same request ID, so logs show one user action.
 * - Every outcome becomes a small, typed result a page can show calmly. Pages never see raw
 *   HTTP errors.
 *
 * Service-specific clients (`user-service.ts`, `catalog.ts`) add their own headers and paths.
 */

import { unstable_rethrow } from "next/navigation";

export interface FieldError {
  loc: (string | number)[];
  msg: string;
  type: string;
}

/** Why a call didn't succeed, in terms a page can act on. */
export type FailureReason =
  | "not_found" // 404
  | "unauthorized" // 401: the service didn't accept the token
  | "invalid" // 422: the data we sent broke a rule (see `errors`)
  | "unavailable" // 503, timeout or network error: try again later
  | "error"; // anything unexpected

export type ServiceResult<T> =
  | { ok: true; data: T }
  | { ok: false; reason: FailureReason; status: number | null; errors?: FieldError[] };

export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

export interface RequestOptions {
  method?: "GET" | "PUT" | "DELETE" | "POST";
  body?: unknown;
  headers?: Record<string, string>;
  fetchImpl?: FetchLike;
  timeoutMs: number;
  /** Extra attempts when the service is unavailable. Only for idempotent calls. */
  retries?: number;
  requestId?: string;
}

export async function callService<T>(url: string, options: RequestOptions): Promise<ServiceResult<T>> {
  const { retries = 0, requestId = crypto.randomUUID(), ...rest } = options;
  // Same request ID on every attempt: the logs show one user action, tried N times.
  let result = await attempt<T>(url, { ...rest, requestId });
  for (let i = 0; i < retries && !result.ok && result.reason === "unavailable"; i++) {
    result = await attempt<T>(url, { ...rest, requestId });
  }
  return result;
}

async function attempt<T>(
  url: string,
  options: Omit<RequestOptions, "retries"> & { requestId: string },
): Promise<ServiceResult<T>> {
  const { method = "GET", body, headers = {}, fetchImpl = fetch, timeoutMs, requestId } = options;

  let response: Response;
  try {
    response = await fetchImpl(url, {
      method,
      signal: AbortSignal.timeout(timeoutMs),
      headers: {
        ...headers,
        "X-Request-ID": requestId,
        Accept: "application/json",
        ...(body === undefined ? {} : { "Content-Type": "application/json" }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store", // fresh on every request (and personal data is never shared)
    });
  } catch (error) {
    // Next.js stops unfinished work with special errors (e.g. during a background
    // pre-render). Those aren't outages: hand them back to Next.js instead of hiding them.
    unstable_rethrow(error);
    // Timeout, connection refused, DNS failure: the service didn't answer.
    return { ok: false, reason: "unavailable", status: null };
  }

  if (response.status === 204) return { ok: true, data: undefined as T };
  if (response.ok) {
    try {
      return { ok: true, data: (await response.json()) as T };
    } catch {
      return { ok: false, reason: "error", status: response.status };
    }
  }

  const status = response.status;
  if (status === 401) return { ok: false, reason: "unauthorized", status };
  if (status === 404) return { ok: false, reason: "not_found", status };
  if (status === 422) return { ok: false, reason: "invalid", status, errors: await readErrors(response) };
  if (status === 503) return { ok: false, reason: "unavailable", status };
  return { ok: false, reason: "error", status };
}

async function readErrors(response: Response): Promise<FieldError[]> {
  try {
    const problem: unknown = await response.json();
    if (problem && typeof problem === "object" && Array.isArray((problem as { errors?: unknown }).errors)) {
      return (problem as { errors: FieldError[] }).errors;
    }
  } catch {
    // Not JSON: no details to report.
  }
  return [];
}
