import type { MovieSummary } from "@/lib/api/catalog";

import { MovieCard } from "./MovieCard";

/** A responsive grid of movie cards: 2 per row on a phone, up to 6 on a wide screen. */
export function MovieGrid({ movies, label }: { movies: MovieSummary[]; label: string }) {
  return (
    <ul aria-label={label} className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6">
      {movies.map((movie) => (
        <li key={movie.id}>
          <MovieCard movie={movie} />
        </li>
      ))}
    </ul>
  );
}
