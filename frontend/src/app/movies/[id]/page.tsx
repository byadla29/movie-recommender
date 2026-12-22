import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { DataCredit } from "@/components/movie/DataCredit";
import { PosterPlaceholder } from "@/components/movie/PosterPlaceholder";
import { WatchlistButton } from "@/components/movie/WatchlistButton";
import type { MovieDetails } from "@/lib/api/catalog";
import { getCatalogMovie } from "@/lib/api/catalog.server";
import { whichAreInMyWatchlist } from "@/lib/api/user-service.server";
import { requireSignedIn } from "@/lib/identity.server";
import { formatRuntime, nativeTitle, popularityText, releaseText } from "@/lib/movie-format";
import { labelFor, languageName } from "@/lib/vocab";
import { isMovieId } from "@/lib/watchlist";

import { toggleWatchlist } from "../../watchlist/actions";

export const metadata: Metadata = { title: "Movie · Movie Discovery" };

const IMDB_ID = /^tt\d{1,10}$/;
const WIKIDATA_ID = /^Q\d{1,12}$/;

/** One movie's details. Signed-in users only (docs/frontend-design.md §2). */
export default function MoviePage({ params }: PageProps<"/movies/[id]">) {
  return (
    <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-10 sm:px-6">
      <Link href="/search" className="text-sm underline underline-offset-4">
        ← Search movies
      </Link>
      <Suspense fallback={<p role="status" className="mt-6">Loading…</p>}>
        <Movie params={params} />
      </Suspense>
      <DataCredit />
    </main>
  );
}

async function Movie({ params }: Pick<PageProps<"/movies/[id]">, "params">) {
  await requireSignedIn();
  const { id } = await params;
  if (!isMovieId(id)) notFound(); // can't be a movie id: don't even ask catalog

  // Two independent calls, made at the same time: the film, and whether I saved it.
  const [result, saved] = await Promise.all([getCatalogMovie(id), whichAreInMyWatchlist([id])]);
  if (!result.ok && result.reason === "not_found") notFound();
  if (!result.ok) {
    return (
      <p role="alert" className="mt-6">
        This film&apos;s details are temporarily unavailable. Please try again in a moment.
      </p>
    );
  }
  // If user-service didn't answer, offer "Add": adding is idempotent, so pressing it for a
  // film that was already saved just confirms it.
  return <MovieView movie={result.data} saved={saved.ok && saved.data.movie_ids.includes(id)} />;
}

function MovieView({ movie, saved }: { movie: MovieDetails; saved: boolean }) {
  const native = nativeTitle(movie);
  const released = releaseText(movie);
  const imdb = movie.external_ids.imdb;
  const wikidata = movie.external_ids.wikidata;
  const facts: [string, string | null][] = [
    ["Released", released],
    ["Runtime", movie.runtime_minutes === null ? null : formatRuntime(movie.runtime_minutes)],
    ["Original language", movie.original_language ? labelFor(movie.original_language) : null],
    ["Spoken languages", movie.spoken_languages.length > 0 ? movie.spoken_languages.map(labelFor).join(", ") : null],
    ["Genres", movie.genres.length > 0 ? movie.genres.map(labelFor).join(", ") : null],
    ["Countries", movie.production_countries.length > 0 ? movie.production_countries.map(labelFor).join(", ") : null],
  ];

  return (
    <article className="mt-6 grid gap-8 sm:grid-cols-[minmax(0,14rem)_1fr]">
      <div className="max-w-56">
        <PosterPlaceholder
          id={movie.id}
          title={movie.title}
          year={movie.release_year}
          language={movie.original_language ? languageName(movie.original_language) : null}
          large
        />
      </div>
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">{movie.title}</h1>
        {native && (
          <p lang={movie.original_language ?? undefined} className="mt-1 text-xl text-zinc-700 dark:text-zinc-300">
            {native}
          </p>
        )}
        <WatchlistButton action={toggleWatchlist} movieId={movie.id} initialSaved={saved} />
        {movie.overview && <p className="mt-4 text-zinc-800 dark:text-zinc-200">{movie.overview}</p>}

        <dl className="mt-6 grid grid-cols-[max-content_1fr] gap-x-6 gap-y-2 text-sm">
          {facts
            .filter((fact): fact is [string, string] => fact[1] !== null)
            .map(([name, value]) => (
              <div key={name} className="contents">
                <dt className="font-medium">{name}</dt>
                <dd>{value}</dd>
              </div>
            ))}
        </dl>

        {movie.popularity && (
          <p className="mt-6 text-sm text-zinc-700 dark:text-zinc-300">{popularityText(movie.popularity)}</p>
        )}

        {(imdb && IMDB_ID.test(imdb)) || (wikidata && WIKIDATA_ID.test(wikidata)) ? (
          <ul aria-label="More about this film elsewhere" className="mt-4 flex gap-4 text-sm">
            {wikidata && WIKIDATA_ID.test(wikidata) && (
              <li>
                <a href={`https://www.wikidata.org/wiki/${wikidata}`} rel="noopener noreferrer" className="underline underline-offset-4">
                  Wikidata
                </a>
              </li>
            )}
            {imdb && IMDB_ID.test(imdb) && (
              <li>
                <a href={`https://www.imdb.com/title/${imdb}/`} rel="noopener noreferrer" className="underline underline-offset-4">
                  IMDb
                </a>
              </li>
            )}
          </ul>
        ) : null}
      </div>
    </article>
  );
}
