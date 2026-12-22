/**
 * Calls from the Next.js server (the BFF) to catalog-service: search, movie details, and the
 * genre/language lists with counts. Movie metadata is public, so no token is sent.
 *
 * docs/service-communication.md §2, calls #3–#4: 800 ms timeout and one retry when catalog is
 * unavailable (reads are safe to repeat). Like every client here, this file takes the base
 * URL as an input so tests can use a fake fetch; `catalog.server.ts` supplies the real one.
 */

import { callService, type FetchLike, type ServiceResult } from "./http";

export type CatalogResult<T> = ServiceResult<T>;

/** A popularity number always says what KIND of number it is (ADR 0002). */
export interface Popularity {
  value: number;
  /** "sitelinks" = Wikipedia language editions with an article on the film (Wikidata). */
  metric: string;
  source: string;
  as_of: string;
}

export interface Rating {
  mean: number;
  count: number;
  source: string;
  as_of: string;
}

export interface MovieSummary {
  id: string;
  title: string;
  original_title: string | null;
  release_date: string | null; // only when the exact day is known
  release_year: number | null;
  runtime_minutes: number | null;
  original_language: string | null;
  spoken_languages: string[];
  genres: string[];
  poster_url: string | null;
  popularity: Popularity | null;
  rating: Rating | null;
}

export interface MovieDetails extends MovieSummary {
  overview: string | null;
  production_countries: string[];
  releases: { country: string; release_date: string | null }[];
  external_ids: Record<string, string>;
  updated_at: string;
}

export interface MoviePage {
  items: MovieSummary[];
  next_cursor: string | null;
}

export interface GenreCount {
  slug: string;
  name: string;
  movie_count: number;
}

export interface LanguageCount {
  code: string;
  name: string | null;
  native_name: string | null;
  movie_count: number;
}

export interface CatalogOptions {
  fetchImpl?: FetchLike;
  timeoutMs?: number;
  requestId?: string;
}

export const CATALOG_TIMEOUT_MS = 800;

function get<T>(baseUrl: string, path: string, options: CatalogOptions): Promise<CatalogResult<T>> {
  const { timeoutMs = CATALOG_TIMEOUT_MS, ...rest } = options;
  return callService<T>(`${baseUrl}${path}`, { ...rest, timeoutMs, retries: 1 });
}

/** `query` is a ready-made query string from `toCatalogQuery` (lib/search.ts). */
export function searchMovies(baseUrl: string, query: string, options: CatalogOptions = {}) {
  return get<MoviePage>(baseUrl, query ? `/v1/movies?${query}` : "/v1/movies", options);
}

export function getMovie(baseUrl: string, id: string, options: CatalogOptions = {}) {
  return get<MovieDetails>(baseUrl, `/v1/movies/${encodeURIComponent(id)}`, options);
}

export function getGenres(baseUrl: string, options: CatalogOptions = {}) {
  return get<{ items: GenreCount[] }>(baseUrl, "/v1/genres", options);
}

export function getLanguages(baseUrl: string, options: CatalogOptions = {}) {
  return get<{ items: LanguageCount[] }>(baseUrl, "/v1/languages", options);
}

export interface BatchGetResult {
  items: MovieSummary[]; // found movies, in the order asked
  missing: string[]; // asked ids that don't exist (any more)
}

/**
 * Up to 100 movies by id in one call (catalog `POST /v1/movies/batch-get`). It is a read
 * sent as POST only because 100 ids don't fit nicely in a URL, so one retry is safe.
 */
export function batchGetMovies(baseUrl: string, ids: string[], options: CatalogOptions = {}) {
  const { timeoutMs = CATALOG_TIMEOUT_MS, ...rest } = options;
  return callService<BatchGetResult>(`${baseUrl}/v1/movies/batch-get`, {
    ...rest,
    method: "POST",
    body: { ids },
    timeoutMs,
    retries: 1,
  });
}
