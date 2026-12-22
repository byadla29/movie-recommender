"use server";

/**
 * Server Actions for the watchlist button and the watchlist page. Each one checks the session
 * itself (through the helpers it calls) and the movie id: an action is a public endpoint,
 * whatever page its form is on, so nothing sent by the browser is trusted.
 */
import { refresh } from "next/cache";

import { addToMyWatchlist, removeFromMyWatchlist } from "@/lib/api/user-service.server";
import {
  addFailureMessage,
  isMovieId,
  REMOVE_FAILURE_MESSAGE,
  type WatchlistState,
} from "@/lib/watchlist";

/** The movie page's button: adds or removes, depending on `saved` sent by the button. */
export async function toggleWatchlist(previous: WatchlistState, formData: FormData): Promise<WatchlistState> {
  const movieId = formData.get("movie_id");
  const wanted = formData.get("saved");
  // Only exact values count; anything else is refused, never guessed.
  if (!isMovieId(movieId) || (wanted !== "true" && wanted !== "false")) {
    return { saved: previous.saved, error: "Please try again." };
  }

  if (wanted === "true") {
    const result = await addToMyWatchlist(movieId);
    if (!result.ok) return { saved: previous.saved, error: addFailureMessage(result) };
    return { saved: true, error: null };
  }

  const result = await removeFromMyWatchlist(movieId);
  if (!result.ok) return { saved: previous.saved, error: REMOVE_FAILURE_MESSAGE };
  return { saved: false, error: null };
}

/** The watchlist page's Remove button: removes, then reloads the page's list. */
export async function removeFromWatchlist(_previous: string | null, formData: FormData): Promise<string | null> {
  const movieId = formData.get("movie_id");
  if (!isMovieId(movieId)) return "Please try again.";

  const result = await removeFromMyWatchlist(movieId);
  if (!result.ok) return REMOVE_FAILURE_MESSAGE;
  refresh(); // show the list without this film
  return null;
}
