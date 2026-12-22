import { beforeEach, describe, expect, it, vi } from "vitest";

import type { WatchlistState } from "@/lib/watchlist";

const api = vi.hoisted(() => ({ addToMyWatchlist: vi.fn(), removeFromMyWatchlist: vi.fn() }));
const cache = vi.hoisted(() => ({ refresh: vi.fn() }));
vi.mock("@/lib/api/user-service.server", () => api);
vi.mock("next/cache", () => cache);

const { removeFromWatchlist, toggleWatchlist } = await import("./actions");

const ID = "c78a9e88-a25b-47d4-9ecb-d5598f73d997";
const NOT_SAVED: WatchlistState = { saved: false, error: null };
const SAVED: WatchlistState = { saved: true, error: null };

function form(entries: Record<string, string>): FormData {
  const data = new FormData();
  for (const [key, value] of Object.entries(entries)) data.append(key, value);
  return data;
}

describe("toggleWatchlist", () => {
  beforeEach(() => vi.clearAllMocks());

  it("adds the film when asked to save it", async () => {
    api.addToMyWatchlist.mockResolvedValue({ ok: true, data: { movie_id: ID, added_at: "t" } });

    const state = await toggleWatchlist(NOT_SAVED, form({ movie_id: ID, saved: "true" }));

    expect(api.addToMyWatchlist).toHaveBeenCalledWith(ID);
    expect(state).toEqual(SAVED);
  });

  it("removes the film when asked to unsave it", async () => {
    api.removeFromMyWatchlist.mockResolvedValue({ ok: true, data: undefined });

    const state = await toggleWatchlist(SAVED, form({ movie_id: ID, saved: "false" }));

    expect(api.removeFromMyWatchlist).toHaveBeenCalledWith(ID);
    expect(state).toEqual(NOT_SAVED);
  });

  it.each([
    [404, "not_found", /no longer in the catalog/],
    [409, "error", /full/],
    [503, "unavailable", /Nothing was saved/],
  ])("keeps 'not saved' and explains a %i", async (status, reason, message) => {
    api.addToMyWatchlist.mockResolvedValue({ ok: false, reason, status });

    const state = await toggleWatchlist(NOT_SAVED, form({ movie_id: ID, saved: "true" }));

    expect(state.saved).toBe(false); // we never pretend it was saved
    expect(state.error).toMatch(message);
  });

  it("keeps 'saved' when removing fails", async () => {
    api.removeFromMyWatchlist.mockResolvedValue({ ok: false, reason: "unavailable", status: null });

    const state = await toggleWatchlist(SAVED, form({ movie_id: ID, saved: "false" }));

    expect(state).toEqual({ saved: true, error: expect.stringMatching(/couldn't remove/) });
  });

  it.each([
    { movie_id: "not-a-uuid", saved: "true" },
    { movie_id: ID, saved: "yes" },
    { saved: "true" },
  ])("calls nothing for a tampered form %o", async (entries) => {
    const state = await toggleWatchlist(NOT_SAVED, form(entries as Record<string, string>));

    expect(api.addToMyWatchlist).not.toHaveBeenCalled();
    expect(api.removeFromMyWatchlist).not.toHaveBeenCalled();
    expect(state).toEqual({ saved: false, error: "Please try again." });
  });

  it("lets the sign-in check stop a signed-out request (nothing is caught)", async () => {
    const signedOut = new Error("NEXT_HTTP_ERROR_FALLBACK;401");
    api.addToMyWatchlist.mockRejectedValue(signedOut);

    await expect(toggleWatchlist(NOT_SAVED, form({ movie_id: ID, saved: "true" }))).rejects.toBe(signedOut);
  });
});

describe("removeFromWatchlist", () => {
  beforeEach(() => vi.clearAllMocks());

  it("removes, then refreshes the page's list", async () => {
    api.removeFromMyWatchlist.mockResolvedValue({ ok: true, data: undefined });

    expect(await removeFromWatchlist(null, form({ movie_id: ID }))).toBeNull();
    expect(cache.refresh).toHaveBeenCalledOnce();
  });

  it("explains a failure and doesn't refresh", async () => {
    api.removeFromMyWatchlist.mockResolvedValue({ ok: false, reason: "unavailable", status: null });

    expect(await removeFromWatchlist(null, form({ movie_id: ID }))).toMatch(/couldn't remove/);
    expect(cache.refresh).not.toHaveBeenCalled();
  });

  it("refuses an id that isn't a UUID", async () => {
    expect(await removeFromWatchlist(null, form({ movie_id: "x" }))).toBe("Please try again.");
    expect(api.removeFromMyWatchlist).not.toHaveBeenCalled();
  });
});
