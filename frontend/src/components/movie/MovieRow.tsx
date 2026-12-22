import Link from "next/link";

import type { MovieSummary } from "@/lib/api/catalog";

import { MovieCard } from "./MovieCard";

/**
 * A titled, horizontally scrolling row of movie cards with a "See all" link.
 * Presentational only: the page fetches the movies. Each card is a link, so keyboard users
 * can Tab through the row and the browser scrolls the focused card into view.
 */
export function MovieRow({
  id,
  title,
  movies,
  moreHref,
}: {
  id: string;
  title: string;
  movies: MovieSummary[];
  moreHref: string;
}) {
  const headingId = `row-${id}`;
  return (
    <section aria-labelledby={headingId} className="mt-10">
      <div className="flex items-baseline justify-between gap-4">
        <h2 id={headingId} className="text-lg font-semibold">
          {title}
        </h2>
        <Link href={moreHref} className="shrink-0 text-sm font-medium underline underline-offset-4">
          See all<span className="sr-only">: {title}</span>
        </Link>
      </div>
      <ul aria-labelledby={headingId} className="mt-3 flex snap-x gap-4 overflow-x-auto pb-3">
        {movies.map((movie) => (
          <li key={movie.id} className="w-36 shrink-0 snap-start sm:w-40">
            <MovieCard movie={movie} />
          </li>
        ))}
      </ul>
    </section>
  );
}
