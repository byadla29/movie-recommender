"use client";

import { useActionState } from "react";

type RemoveAction = (previous: string | null, formData: FormData) => Promise<string | null>;

/** "Remove" on the watchlist page. On success the server reloads the list without the film. */
export function RemoveFromWatchlist({ action, movieId, label }: { action: RemoveAction; movieId: string; label: string }) {
  const [error, formAction, pending] = useActionState(action, null);

  return (
    <form action={formAction} className="mt-2">
      <input type="hidden" name="movie_id" value={movieId} />
      <button
        type="submit"
        disabled={pending}
        aria-label={`Remove ${label} from watchlist`}
        className="rounded-md border border-zinc-300 px-3 py-1 text-sm font-medium hover:bg-zinc-100 focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-60 dark:border-zinc-700 dark:hover:bg-zinc-800"
      >
        {pending ? "Removing…" : "Remove"}
      </button>
      {error && (
        <p role="alert" className="mt-1 text-sm font-medium text-red-700 dark:text-red-400">
          {error}
        </p>
      )}
    </form>
  );
}
