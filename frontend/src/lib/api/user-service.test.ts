import { redirect } from "next/navigation";
import { describe, expect, it, vi } from "vitest";

import {
  callUserService,
  deleteMyAccountData,
  deleteWatchlistItem,
  getMyPreferences,
  getMyWatchlist,
  getWatchlistContains,
  type Preferences,
  putWatchlistItem,
} from "./user-service";

const BASE = "http://user-service.test";
const TOKEN = "header.payload.signature-of-a-fake-token";

const PREFS: Preferences = {
  country_code: "IN",
  region_code: "IN-AP",
  languages: [
    { code: "te", rank: 1 },
    { code: "en", rank: 2 },
  ],
  genres: ["drama"],
  onboarded_at: "2026-11-20T10:00:00Z",
  updated_at: "2026-11-20T10:00:00Z",
};

function respondWith(status: number, body?: unknown) {
  return vi.fn(async () =>
    body === undefined
      ? new Response(null, { status })
      : new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }),
  );
}

describe("callUserService", () => {
  it("sends the user's token, a request id, and a timeout", async () => {
    const fetchImpl = respondWith(200, PREFS);

    await getMyPreferences(BASE, TOKEN, { fetchImpl, requestId: "req-123" });

    expect(fetchImpl).toHaveBeenCalledOnce();
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe(`${BASE}/v1/me/preferences`);
    const headers = init.headers as Record<string, string>;
    expect(headers.Authorization).toBe(`Bearer ${TOKEN}`);
    expect(headers["X-Request-ID"]).toBe("req-123");
    expect(init.signal).toBeInstanceOf(AbortSignal);
    expect(init.cache).toBe("no-store");
  });

  it("sends JSON bodies for writes", async () => {
    const fetchImpl = respondWith(200, PREFS);

    await callUserService(BASE, "/v1/me/preferences", TOKEN, { method: "PUT", body: { a: 1 }, fetchImpl });

    const [, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit];
    expect(init.method).toBe("PUT");
    expect(init.body).toBe('{"a":1}');
    expect((init.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
  });

  it("returns the data on 200", async () => {
    const result = await getMyPreferences(BASE, TOKEN, { fetchImpl: respondWith(200, PREFS) });

    expect(result).toEqual({ ok: true, data: PREFS });
  });

  it("treats 204 as success with no data", async () => {
    const result = await callUserService(BASE, "/v1/me", TOKEN, {
      method: "DELETE",
      fetchImpl: respondWith(204),
    });

    expect(result.ok).toBe(true);
  });

  it.each([
    [401, "unauthorized"],
    [404, "not_found"],
    [503, "unavailable"],
    [500, "error"],
    [418, "error"],
  ] as const)("maps HTTP %i to %s", async (status, reason) => {
    const result = await getMyPreferences(BASE, TOKEN, {
      fetchImpl: respondWith(status, { title: "x", status }),
    });

    expect(result).toEqual({ ok: false, reason, status });
  });

  it("passes on field errors from a 422", async () => {
    const errors = [{ loc: ["body", "languages", 0], msg: "Not a supported value", type: "unknown_code" }];

    const result = await callUserService(BASE, "/v1/me/preferences", TOKEN, {
      method: "PUT",
      body: {},
      fetchImpl: respondWith(422, { status: 422, errors }),
    });

    expect(result).toEqual({ ok: false, reason: "invalid", status: 422, errors });
  });

  it.each([
    ["a timeout", new DOMException("The operation timed out.", "TimeoutError")],
    ["connection refused", new TypeError("fetch failed")],
  ])("maps %s to unavailable", async (_case, error) => {
    const fetchImpl = vi.fn(async () => {
      throw error;
    });

    const result = await getMyPreferences(BASE, TOKEN, { fetchImpl });

    expect(result).toEqual({ ok: false, reason: "unavailable", status: null });
  });

  it("hands Next.js's own control-flow errors back to Next.js instead of calling them outages", async () => {
    let nextInternal: unknown;
    try {
      redirect("/somewhere"); // throws Next.js's internal NEXT_REDIRECT error
    } catch (error) {
      nextInternal = error;
    }
    const fetchImpl = vi.fn(async () => {
      throw nextInternal;
    });

    await expect(getMyPreferences(BASE, TOKEN, { fetchImpl })).rejects.toBe(nextInternal);
  });

  it("treats a 200 that isn't JSON as an error, not as data", async () => {
    const fetchImpl = vi.fn(async () => new Response("<html>oops</html>", { status: 200 }));

    const result = await getMyPreferences(BASE, TOKEN, { fetchImpl });

    expect(result).toEqual({ ok: false, reason: "error", status: 200 });
  });

  it("retries a read once when the service is unavailable, with the same request id", async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockResolvedValueOnce(new Response(JSON.stringify(PREFS), { status: 200 }));

    const result = await getMyPreferences(BASE, TOKEN, { fetchImpl, requestId: "req-1" });

    expect(result).toEqual({ ok: true, data: PREFS });
    expect(fetchImpl).toHaveBeenCalledTimes(2);
    const ids = fetchImpl.mock.calls.map(([, init]) => (init as RequestInit & { headers: Record<string, string> }).headers["X-Request-ID"]);
    expect(ids).toEqual(["req-1", "req-1"]);
  });

  it("gives up after one retry (bounded)", async () => {
    const fetchImpl = respondWith(503);

    const result = await getMyPreferences(BASE, TOKEN, { fetchImpl });

    expect(result).toEqual({ ok: false, reason: "unavailable", status: 503 });
    expect(fetchImpl).toHaveBeenCalledTimes(2);
  });

  it("does not retry answers that won't change (401, 404)", async () => {
    for (const status of [401, 404]) {
      const fetchImpl = respondWith(status);
      await getMyPreferences(BASE, TOKEN, { fetchImpl });
      expect(fetchImpl).toHaveBeenCalledOnce();
    }
  });

  it("does not retry writes unless asked to", async () => {
    const fetchImpl = respondWith(503);

    await callUserService(BASE, "/v1/me/preferences", TOKEN, { method: "PUT", body: {}, fetchImpl });

    expect(fetchImpl).toHaveBeenCalledOnce();
  });

  it("deletes my account data with DELETE /v1/me and retries up to twice (idempotent)", async () => {
    const fetchImpl = vi
      .fn()
      .mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));

    const result = await deleteMyAccountData(BASE, TOKEN, { fetchImpl });

    expect(result.ok).toBe(true);
    expect(fetchImpl).toHaveBeenCalledTimes(3);
    const [url, init] = fetchImpl.mock.calls[0] as [string, RequestInit];
    expect(url).toBe(`${BASE}/v1/me`);
    expect(init.method).toBe("DELETE");
  });

  it("never puts the token into a result", async () => {
    for (const status of [200, 401, 404, 422, 500, 503]) {
      const result = await getMyPreferences(BASE, TOKEN, { fetchImpl: respondWith(status, PREFS) });
      expect(JSON.stringify(result)).not.toContain(TOKEN);
    }
  });
});

describe("watchlist calls", () => {
  const ID = "c78a9e88-a25b-47d4-9ecb-d5598f73d997";
  const timeouts: number[] = [];
  const realTimeout = AbortSignal.timeout.bind(AbortSignal);

  function recordTimeouts() {
    timeouts.length = 0;
    return vi.spyOn(AbortSignal, "timeout").mockImplementation((ms: number) => {
      timeouts.push(ms);
      return realTimeout(ms);
    });
  }

  it("adds with a 2.5 s timeout and does NOT retry (user-service may spend 1.5 s on catalog)", async () => {
    const spy = recordTimeouts();
    const fetchImpl = respondWith(503);

    const result = await putWatchlistItem(BASE, "token-1", ID, { fetchImpl });

    expect(result).toEqual({ ok: false, reason: "unavailable", status: 503 });
    expect(fetchImpl).toHaveBeenCalledOnce();
    expect(timeouts).toEqual([2500]);
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe(`${BASE}/v1/me/watchlist/${ID}`);
    expect(init.method).toBe("PUT");
    spy.mockRestore();
  });

  it("treats 200 (already saved) as success, like 201", async () => {
    const item = { movie_id: ID, added_at: "2026-12-21T10:00:00Z" };

    expect(await putWatchlistItem(BASE, "t", ID, { fetchImpl: respondWith(200, item) })).toEqual({ ok: true, data: item });
  });

  it("removes with one retry (DELETE is always safe to repeat)", async () => {
    const fetchImpl = vi.fn(async () => {
      throw new TypeError("fetch failed");
    });

    await deleteWatchlistItem(BASE, "t", ID, { fetchImpl });

    expect(fetchImpl).toHaveBeenCalledTimes(2);
    expect((fetchImpl.mock.calls[0] as unknown as [string, RequestInit])[1].method).toBe("DELETE");
  });

  it("lists a page with limit and cursor, escaped", async () => {
    const fetchImpl = respondWith(200, { items: [], next_cursor: null });

    await getMyWatchlist(BASE, "t", { limit: 24, cursor: "a+b/c=" }, { fetchImpl });

    const [url] = fetchImpl.mock.calls[0] as unknown as [string];
    expect(url).toBe(`${BASE}/v1/me/watchlist?limit=24&cursor=a%2Bb%2Fc%3D`);
  });

  it("asks which films are saved with comma-separated ids", async () => {
    const fetchImpl = respondWith(200, { movie_ids: [ID] });

    const result = await getWatchlistContains(BASE, "t", [ID, "91aa0000-0000-4000-8000-000000000002"], { fetchImpl });

    expect(result).toEqual({ ok: true, data: { movie_ids: [ID] } });
    const [url] = fetchImpl.mock.calls[0] as unknown as [string];
    expect(url).toBe(`${BASE}/v1/me/watchlist/contains?movie_ids=${ID}%2C91aa0000-0000-4000-8000-000000000002`);
  });
});
