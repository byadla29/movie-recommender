/**
 * Calls from the Next.js server (the BFF) to user-service, on behalf of the signed-in user.
 *
 * - The user's Clerk token travels as `Authorization: Bearer <token>`; user-service checks it
 *   itself (step 2.3). The token stays on our server: the browser never calls user-service.
 * - Every call has a timeout, so a slow service can't hang the page.
 * - Every outcome becomes a small, typed result the page can show calmly. Pages never see
 *   raw HTTP errors, and nothing here ever includes the token.
 *
 * This file takes the token and URL as inputs (easy to test with a fake fetch). The
 * server-only wrapper that gets them from Clerk lives in `user-service.server.ts`.
 */

import { callService, type FailureReason, type FetchLike, type FieldError, type ServiceResult } from "./http";

export type { FailureReason, FieldError };

export interface RankedLanguage {
  code: string;
  rank: number;
}

export interface Preferences {
  country_code: string;
  region_code: string | null;
  languages: RankedLanguage[];
  genres: string[];
  onboarded_at: string;
  updated_at: string;
}

export type UserServiceResult<T> = ServiceResult<T>;

export interface CallOptions {
  method?: "GET" | "PUT" | "DELETE";
  body?: unknown;
  fetchImpl?: FetchLike;
  timeoutMs?: number;
  /** Extra attempts when the service is unavailable. Only for idempotent calls. */
  retries?: number;
  requestId?: string;
}

// docs/service-communication.md §2, call #1: 1500 ms covers user-service's first token check,
// which downloads the identity provider's public keys; later checks use its cached keys.
export const DEFAULT_TIMEOUT_MS = 1500;

export function callUserService<T>(
  baseUrl: string,
  path: string,
  token: string,
  options: CallOptions = {},
): Promise<UserServiceResult<T>> {
  const { timeoutMs = DEFAULT_TIMEOUT_MS, ...rest } = options;
  return callService<T>(`${baseUrl}${path}`, {
    ...rest,
    timeoutMs,
    headers: { Authorization: `Bearer ${token}` },
  });
}

export interface PreferencesInput {
  country_code: string;
  region_code: string | null;
  languages: string[]; // in order of preference
  genres: string[];
}

export interface Consent {
  purpose: string;
  granted: boolean;
  updated_at: string | null; // null = never answered
}

type ReadOptions = Omit<CallOptions, "method" | "body">;

export function putMyPreferences(
  baseUrl: string,
  token: string,
  body: PreferencesInput,
  options: ReadOptions = {},
): Promise<UserServiceResult<Preferences>> {
  // PUT replaces with exactly this body, so repeating it is harmless: one retry is safe.
  return callUserService<Preferences>(baseUrl, "/v1/me/preferences", token, {
    method: "PUT",
    body,
    retries: 1,
    ...options,
  });
}

export function getMyConsents(
  baseUrl: string,
  token: string,
  options: ReadOptions = {},
): Promise<UserServiceResult<{ consents: Consent[] }>> {
  return callUserService(baseUrl, "/v1/me/consents", token, { retries: 1, ...options });
}

export function putMyConsent(
  baseUrl: string,
  token: string,
  purpose: string,
  granted: boolean,
  options: ReadOptions = {},
): Promise<UserServiceResult<Consent>> {
  return callUserService<Consent>(baseUrl, `/v1/me/consents/${encodeURIComponent(purpose)}`, token, {
    method: "PUT",
    body: { granted },
    retries: 1, // idempotent
    ...options,
  });
}

/**
 * Delete everything user-service stores about me (docs/service-communication.md call #10).
 * "Already gone" is also success (204), so retrying is always safe: 2 retries, 2 s each.
 */
export function deleteMyAccountData(
  baseUrl: string,
  token: string,
  options: ReadOptions = {},
): Promise<UserServiceResult<void>> {
  return callUserService<void>(baseUrl, "/v1/me", token, {
    method: "DELETE",
    retries: 2,
    timeoutMs: 2000,
    ...options,
  });
}

export function getMyPreferences(
  baseUrl: string,
  token: string,
  options: Omit<CallOptions, "method" | "body"> = {},
): Promise<UserServiceResult<Preferences>> {
  // A read changes nothing, so one retry is safe (bounded: never more than 2 attempts).
  return callUserService<Preferences>(baseUrl, "/v1/me/preferences", token, { retries: 1, ...options });
}
