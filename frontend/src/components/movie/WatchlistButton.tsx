"use client";

import { useActionState } from "react";

import type { WatchlistState } from "@/lib/watchlist";

type ToggleWatchlist = (previous: WatchlistState, formData: FormData) => Promise<WatchlistState>;

/**
 * Add to / remove from my watchlist. A plain form posting to a Server Action, so it also
 * works before JavaScript has loaded. The button says what will happen; the status line
 * says what is true now (announced to screen readers when it changes).
 */
export function WatchlistButton({
  action,
  movieId,
  initialSaved,
}: {
  action: ToggleWatchlist;
  movieId: string;
  initialSaved: boolean;
}) {
  const [state, formAction, pending] = useActionState(action, { saved: initialSaved, error: null });

  return (
    <form action={formAction} className="mt-6 space-y-2">
      <input type="hidden" name="movie_id" value={movieId} />
      <input type="hidden" name="saved" value={state.saved ? "false" : "true"} />
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="submit"
          disabled={pending}
          className={
            state.saved
              ? "rounded-md border border-zinc-300 px-4 py-2 font-medium hover:bg-zinc-100 focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-60 dark:border-zinc-700 dark:hover:bg-zinc-800"
              : "rounded-md bg-zinc-900 px-4 py-2 font-medium text-white hover:bg-zinc-700 focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-60 dark:bg-zinc-100 dark:text-zinc-900 dark:hover:bg-zinc-300"
          }
        >
          {pending ? "Saving…" : state.saved ? "Remove from watchlist" : "Add to watchlist"}
        </button>
        <p role="status" className="text-sm text-zinc-700 dark:text-zinc-300">
          {state.saved ? "✓ In your watchlist" : ""}
        </p>
      </div>
      {state.error && (
        <p role="alert" className="text-sm font-medium text-red-700 dark:text-red-400">
          {state.error}
        </p>
      )}
    </form>
  );
}
