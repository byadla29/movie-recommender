import { describe, expect, it, vi } from "vitest";

import { batchGetMovies, CATALOG_TIMEOUT_MS, getMovie, type MoviePage, searchMovies } from "./catalog";

const BASE = "http://catalog.test";
const PAGE: MoviePage = { items: [], next_cursor: null };

function respondWith(status: number, body?: unknown) {
  return vi.fn(async () =>
    body === undefined
      ? new Response(null, { status })
      : new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }),
  );
}

describe("catalog client", () => {
  it("searches with the query string it is given, no token, and a timeout", async () => {
    const fetchImpl = respondWith(200, PAGE);

    const result = await searchMovies(BASE, "q=baahubali&limit=24", { fetchImpl, requestId: "req-1" });

    expect(result).toEqual({ ok: true, data: PAGE });
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe(`${BASE}/v1/movies?q=baahubali&limit=24`);
    const headers = init.headers as Record<string, string>;
    expect(headers.Authorization).toBeUndefined(); // public data: no token leaves our server
    expect(headers["X-Request-ID"]).toBe("req-1");
    expect(init.signal).toBeInstanceOf(AbortSignal);
  });

  it("uses the documented 800 ms timeout", () => {
    expect(CATALOG_TIMEOUT_MS).toBe(800);
  });

  it("escapes the movie id in the path", async () => {
    const fetchImpl = respondWith(404);

    await getMovie(BASE, "../v1/genres?x=1", { fetchImpl });

    const [url] = fetchImpl.mock.calls[0] as unknown as [string];
    expect(url).toBe(`${BASE}/v1/movies/..%2Fv1%2Fgenres%3Fx%3D1`);
  });

  it("reports an unknown movie as not_found without retrying", async () => {
    const fetchImpl = respondWith(404);

    const result = await getMovie(BASE, "0b6c1e5e-2f4a-4c1e-9d55-6a1f3e2b7c90", { fetchImpl });

    expect(result).toEqual({ ok: false, reason: "not_found", status: 404 });
    expect(fetchImpl).toHaveBeenCalledOnce();
  });

  it("retries once when catalog is unavailable, then gives up", async () => {
    const fetchImpl = vi.fn(async () => {
      throw new TypeError("fetch failed");
    });

    const result = await searchMovies(BASE, "", { fetchImpl });

    expect(result).toEqual({ ok: false, reason: "unavailable", status: null });
    expect(fetchImpl).toHaveBeenCalledTimes(2);
  });

  it("passes on catalog's field errors from a 422", async () => {
    const errors = [{ loc: ["query", "cursor"], msg: "Invalid cursor", type: "value_error" }];

    const result = await searchMovies(BASE, "cursor=old", { fetchImpl: respondWith(422, { errors }) });

    expect(result).toEqual({ ok: false, reason: "invalid", status: 422, errors });
  });
});

describe("batchGetMovies", () => {
  it("POSTs the ids as JSON and returns found + missing", async () => {
    const answer = { items: [], missing: ["0b6c1e5e-2f4a-4c1e-9d55-6a1f3e2b7c90"] };
    const fetchImpl = respondWith(200, answer);

    const result = await batchGetMovies(BASE, ["0b6c1e5e-2f4a-4c1e-9d55-6a1f3e2b7c90"], { fetchImpl });

    expect(result).toEqual({ ok: true, data: answer });
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe(`${BASE}/v1/movies/batch-get`);
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ ids: ["0b6c1e5e-2f4a-4c1e-9d55-6a1f3e2b7c90"] });
  });

  it("retries once when catalog is unavailable (it is a read)", async () => {
    const fetchImpl = respondWith(503);

    await batchGetMovies(BASE, ["0b6c1e5e-2f4a-4c1e-9d55-6a1f3e2b7c90"], { fetchImpl });

    expect(fetchImpl).toHaveBeenCalledTimes(2);
  });
});
