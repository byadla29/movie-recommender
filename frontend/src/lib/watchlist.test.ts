import { describe, expect, it } from "vitest";

import type { MovieSummary } from "./api/catalog";
import { addFailureMessage, isMovieId, joinWatchlist, parseWatchlistCursor } from "./watchlist";

const A = "0b6c1e5e-2f4a-4c1e-9d55-6a1f3e2b7c90";
const B = "91aa0000-0000-4000-8000-000000000002";
const C = "c78a9e88-a25b-47d4-9ecb-d5598f73d997";

function movie(id: string, title: string): MovieSummary {
  return {
    id,
    title,
    original_title: null,
    release_date: null,
    release_year: 2015,
    runtime_minutes: null,
    original_language: "te",
    spoken_languages: [],
    genres: [],
    poster_url: null,
    popularity: null,
    rating: null,
  };
}

describe("joinWatchlist", () => {
  it("keeps the watchlist's order (newest first), whatever order catalog answers in", () => {
    const items = [
      { movie_id: A, added_at: "2026-12-21T10:00:00Z" },
      { movie_id: C, added_at: "2026-12-20T10:00:00Z" },
    ];

    const entries = joinWatchlist(items, [movie(C, "Baahubali"), movie(A, "RRR")]);

    expect(entries.map((e) => (e.kind === "movie" ? e.movie.title : e.movieId))).toEqual(["RRR", "Baahubali"]);
    expect(entries[0].addedAt).toBe("2026-12-21T10:00:00Z");
  });

  it("marks a saved film that catalog no longer has as missing, in its place", () => {
    const items = [
      { movie_id: A, added_at: "t3" },
      { movie_id: B, added_at: "t2" },
      { movie_id: C, added_at: "t1" },
    ];

    const entries = joinWatchlist(items, [movie(A, "RRR"), movie(C, "Baahubali")]);

    expect(entries.map((e) => e.kind)).toEqual(["movie", "missing", "movie"]);
    expect(entries[1]).toEqual({ kind: "missing", movieId: B, addedAt: "t2" });
  });
});

describe("addFailureMessage", () => {
  it.each([
    [{ ok: false as const, reason: "error" as const, status: 409 }, /full \(1,000 films\)/],
    [{ ok: false as const, reason: "not_found" as const, status: 404 }, /no longer in the catalog/],
    [{ ok: false as const, reason: "unavailable" as const, status: 503 }, /Nothing was saved.*few seconds/],
    [{ ok: false as const, reason: "unavailable" as const, status: null }, /Nothing was saved/],
    [{ ok: false as const, reason: "unauthorized" as const, status: 401 }, /couldn't save/],
  ])("explains %o in words", (result, message) => {
    expect(addFailureMessage(result)).toMatch(message);
  });
});

describe("parseWatchlistCursor / isMovieId", () => {
  it("accepts a normal cursor and ignores empty, repeated or oversized ones", () => {
    expect(parseWatchlistCursor("eyJhIjoi")).toBe("eyJhIjoi");
    expect(parseWatchlistCursor(["first", "second"])).toBe("first");
    expect(parseWatchlistCursor(undefined)).toBeNull();
    expect(parseWatchlistCursor("")).toBeNull();
    expect(parseWatchlistCursor("x".repeat(201))).toBeNull();
  });

  it("accepts only UUIDs as movie ids", () => {
    expect(isMovieId(C)).toBe(true);
    expect(isMovieId("abc")).toBe(false);
    expect(isMovieId(`${C}/../x`)).toBe(false);
    expect(isMovieId(null)).toBe(false);
  });
});
