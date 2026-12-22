import Link from "next/link";

import type { MovieSummary } from "@/lib/api/catalog";
import { nativeTitle, titleWithYear } from "@/lib/movie-format";
import { labelFor, languageName } from "@/lib/vocab";

import { PosterPlaceholder } from "./PosterPlaceholder";

/**
 * One movie in a grid: placeholder poster, title, native-script title, year and language.
 * The whole card is one link whose accessible name is "Title (Year)".
 */
export function MovieCard({ movie }: { movie: MovieSummary }) {
  const native = nativeTitle(movie);
  const facts = [
    movie.release_year === null ? null : String(movie.release_year),
    movie.original_language ? languageName(movie.original_language) : null,
    movie.genres.length > 0 ? movie.genres.slice(0, 2).map(labelFor).join(", ") : null,
  ].filter((fact): fact is string => fact !== null);

  return (
    <Link
      href={`/movies/${movie.id}`}
      aria-label={titleWithYear(movie)}
      className="group block rounded-lg p-1 focus-visible:outline-2 focus-visible:outline-offset-2"
    >
      <PosterPlaceholder
        id={movie.id}
        title={movie.title}
        year={movie.release_year}
        language={movie.original_language ? languageName(movie.original_language) : null}
      />
      <p className="mt-2 line-clamp-2 font-medium group-hover:underline">{movie.title}</p>
      {native && (
        // lang: the browser picks a font for this script, screen readers pronounce it right.
        <p lang={movie.original_language ?? undefined} className="line-clamp-1 text-sm text-zinc-600 dark:text-zinc-400">
          {native}
        </p>
      )}
      {facts.length > 0 && <p className="mt-1 text-xs text-zinc-600 dark:text-zinc-400">{facts.join(" · ")}</p>}
    </Link>
  );
}
