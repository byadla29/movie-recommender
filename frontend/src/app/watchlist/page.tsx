import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { DataCredit } from "@/components/movie/DataCredit";
import { MovieCard } from "@/components/movie/MovieCard";
import { RemoveFromWatchlist } from "@/components/movie/RemoveFromWatchlist";
import { getCatalogMoviesByIds } from "@/lib/api/catalog.server";
import { getMyWatchlistPage } from "@/lib/api/user-service.server";
import { titleWithYear } from "@/lib/movie-format";
import { joinWatchlist, parseWatchlistCursor, WATCHLIST_PAGE_SIZE, type WatchlistEntry } from "@/lib/watchlist";

import { removeFromWatchlist } from "./actions";

export const metadata: Metadata = { title: "Watchlist · Movie Discovery" };

/** My saved films, newest first. Signed-in users only (docs/frontend-design.md §2). */
export default function WatchlistPage({ searchParams }: PageProps<"/watchlist">) {
  return (
    <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-10 sm:px-6">
      <h1 className="text-2xl font-semibold tracking-tight">Your watchlist</h1>
      <Suspense fallback={<p role="status" className="mt-6">Loading your watchlist…</p>}>
        <Watchlist searchParams={searchParams} />
      </Suspense>
      <DataCredit />
    </main>
  );
}

const FIRST_PAGE_LINK = (
  <Link href="/watchlist" className="font-medium underline underline-offset-4">
    Back to the first page
  </Link>
);

async function Watchlist({ searchParams }: Pick<PageProps<"/watchlist">, "searchParams">) {
  const cursor = parseWatchlistCursor((await searchParams).cursor);

  // 1. Which films did I save? (user-service; signed out → sign-in inside this call)
  const page = await getMyWatchlistPage(WATCHLIST_PAGE_SIZE, cursor);
  if (!page.ok && page.reason === "invalid") {
    return <p className="mt-6">This page link has expired. {FIRST_PAGE_LINK}</p>;
  }
  if (!page.ok) {
    return (
      <p role="alert" className="mt-6">
        Your watchlist is temporarily unavailable. Please try again in a moment.
      </p>
    );
  }
  const { items, next_cursor } = page.data;
  if (items.length === 0) {
    return cursor ? (
      <p className="mt-6">No more films. {FIRST_PAGE_LINK}</p>
    ) : (
      <p className="mt-6">
        Nothing saved yet.{" "}
        <Link href="/search" className="font-medium underline underline-offset-4">
          Search for films
        </Link>{" "}
        and press &ldquo;Add to watchlist&rdquo; on any film.
      </p>
    );
  }

  // 2. What are those films? (catalog, all of them in one call)
  const movies = await getCatalogMoviesByIds(items.map((item) => item.movie_id));
  if (!movies.ok) {
    return (
      <p role="alert" className="mt-6">
        Film details are temporarily unavailable, so your watchlist can&apos;t be shown. Nothing was lost; please
        try again in a moment.
      </p>
    );
  }

  const entries = joinWatchlist(items, movies.data.items);
  return (
    <>
      <ul aria-label="Saved films" className="mt-6 grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6">
        {entries.map((entry) => (
          <li key={entry.kind === "movie" ? entry.movie.id : entry.movieId}>
            <Entry entry={entry} />
          </li>
        ))}
      </ul>
      <nav aria-label="Watchlist pages" className="mt-8 flex gap-6">
        {cursor && FIRST_PAGE_LINK}
        {next_cursor && (
          <Link href={`/watchlist?cursor=${encodeURIComponent(next_cursor)}`} className="font-medium underline underline-offset-4">
            Next page
          </Link>
        )}
      </nav>
    </>
  );
}

function Entry({ entry }: { entry: WatchlistEntry }) {
  if (entry.kind === "missing") {
    return (
      <div className="p-1">
        <div className="flex aspect-[2/3] w-full items-center justify-center rounded-md border border-dashed border-zinc-400 p-3 text-center text-sm text-zinc-700 dark:border-zinc-600 dark:text-zinc-300">
          No longer available
        </div>
        <p className="mt-2 text-sm text-zinc-700 dark:text-zinc-300">This film was removed from the catalog.</p>
        <RemoveFromWatchlist action={removeFromWatchlist} movieId={entry.movieId} label="this unavailable film" />
      </div>
    );
  }
  return (
    <>
      <MovieCard movie={entry.movie} />
      <div className="px-1">
        <RemoveFromWatchlist action={removeFromWatchlist} movieId={entry.movie.id} label={titleWithYear(entry.movie)} />
      </div>
    </>
  );
}
