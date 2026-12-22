/**
 * Watchlist rules that need no server: the button's state and messages, and how one page of
 * the watchlist is put together from two services.
 *
 * user-service stores only WHICH films you saved (ids + when). catalog-service knows what
 * those films ARE. The watchlist page asks user-service for one page of ids, then catalog
 * for those films in ONE batch call, and joins the two answers here. No service reads
 * another's tables (CLAUDE.md: no cross-service SQL).
 */
import type { MovieSummary } from "./api/catalog";
import type { ServiceResult } from "./api/http";
import type { WatchlistItem } from "./api/user-service";

export const WATCHLIST_PAGE_SIZE = 24;
// user-service accepts cursors up to 200 characters; anything longer can't be one of ours.
const MAX_CURSOR_LENGTH = 200;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function isMovieId(value: unknown): value is string {
  return typeof value === "string" && UUID.test(value);
}

/** What the watchlist button shows: saved or not, and a message after a failed attempt. */
export interface WatchlistState {
  saved: boolean;
  error: string | null;
}

/** The words the user sees when adding didn't work. Never a raw status code. */
export function addFailureMessage(result: Extract<ServiceResult<unknown>, { ok: false }>): string {
  if (result.status === 409) return "Your watchlist is full (1,000 films). Remove some to add more.";
  if (result.reason === "not_found") return "This film is no longer in the catalog, so it can't be saved.";
  if (result.reason === "unavailable") {
    return "We couldn't confirm this film right now. Nothing was saved; please try again in a few seconds.";
  }
  return "We couldn't save this film. Please try again in a moment.";
}

export const REMOVE_FAILURE_MESSAGE = "We couldn't remove this film. Please try again in a moment.";

/** The `cursor` from the page URL, if it can be one; otherwise start from the first page. */
export function parseWatchlistCursor(raw: string | string[] | undefined): string | null {
  const value = Array.isArray(raw) ? raw[0] : raw;
  if (!value || value.length > MAX_CURSOR_LENGTH) return null;
  return value;
}

export type WatchlistEntry =
  | { kind: "movie"; movie: MovieSummary; addedAt: string }
  // Saved earlier, but catalog doesn't have it any more: shown so it can be removed.
  | { kind: "missing"; movieId: string; addedAt: string };

/**
 * Put the saved items (newest first) together with the films catalog returned. The order
 * always comes from the watchlist; a film catalog didn't return becomes a "missing" entry.
 */
export function joinWatchlist(items: WatchlistItem[], movies: MovieSummary[]): WatchlistEntry[] {
  const byId = new Map(movies.map((movie) => [movie.id, movie]));
  return items.map((item) => {
    const movie = byId.get(item.movie_id);
    return movie
      ? { kind: "movie", movie, addedAt: item.added_at }
      : { kind: "missing", movieId: item.movie_id, addedAt: item.added_at };
  });
}
