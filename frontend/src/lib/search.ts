/**
 * The search page's URL is its state: `/search?q=baahubali&language=te&sort=popularity`.
 * That makes every search shareable and bookmarkable, and the form works without JavaScript
 * (a plain GET form just changes the URL).
 *
 * This file turns that URL into filters for catalog-service. Values that can't be right
 * (a year like "abc", a genre with spaces) are dropped and reported, never sent on.
 * Pure functions only: easy to test, no fetching here.
 */

import type { Option } from "@/lib/vocab";

export type SortOption = "relevance" | "popularity" | "release_date";

/** "rating" is left out on purpose: Wikidata has no ratings, so it would order nothing. */
export const SORT_OPTIONS: { value: SortOption; label: string }[] = [
  { value: "relevance", label: "Best match" },
  { value: "popularity", label: "Most Wikipedia articles" },
  { value: "release_date", label: "Newest first" },
];

export const MIN_YEAR = 1870;
export const MAX_YEAR = 2100;
const MAX_QUERY_LENGTH = 100;
const MAX_CURSOR_LENGTH = 500;
const SLUG = /^[a-z]+(-[a-z]+)*$/;
const LANGUAGE = /^[a-z]{2,3}$/;

export interface SearchFilters {
  q: string | null;
  genre: string | null;
  language: string | null;
  yearFrom: number | null;
  yearTo: number | null;
  sort: SortOption | null; // null = catalog's default (best match with text, else popularity)
  cursor: string | null;
}

export interface ParsedSearch {
  filters: SearchFilters;
  /** Messages for the user; when there are any, the page doesn't search. */
  problems: string[];
}

type RawParams = Record<string, string | string[] | undefined>;

function first(raw: RawParams, key: string): string | null {
  const value = raw[key];
  const text = (Array.isArray(value) ? value[0] : value)?.trim();
  return text ? text : null;
}

function year(text: string | null, label: string, problems: string[]): number | null {
  if (text === null) return null;
  const value = /^\d{4}$/.test(text) ? Number(text) : NaN;
  if (Number.isNaN(value) || value < MIN_YEAR || value > MAX_YEAR) {
    problems.push(`${label} must be a year between ${MIN_YEAR} and ${MAX_YEAR}.`);
    return null;
  }
  return value;
}

export function parseSearchParams(raw: RawParams): ParsedSearch {
  const problems: string[] = [];

  let q = first(raw, "q");
  if (q !== null && q.length > MAX_QUERY_LENGTH) {
    problems.push(`Search text can be at most ${MAX_QUERY_LENGTH} characters.`);
    q = null;
  }
  const genreText = first(raw, "genre");
  const genre = genreText !== null && SLUG.test(genreText) ? genreText : null;
  const languageText = first(raw, "language");
  const language = languageText !== null && LANGUAGE.test(languageText) ? languageText : null;
  if ((genreText !== null && genre === null) || (languageText !== null && language === null)) {
    problems.push("That genre or language isn't one we know.");
  }

  const yearFrom = year(first(raw, "year_from"), "“From year”", problems);
  const yearTo = year(first(raw, "year_to"), "“To year”", problems);
  if (yearFrom !== null && yearTo !== null && yearFrom > yearTo) {
    problems.push("“From year” must not be after “To year”.");
  }

  const sortText = first(raw, "sort");
  let sort = SORT_OPTIONS.some((o) => o.value === sortText) ? (sortText as SortOption) : null;
  if (sort === "relevance" && q === null) sort = null; // "best match" needs search text

  const cursorText = first(raw, "cursor");
  const cursor = cursorText !== null && cursorText.length <= MAX_CURSOR_LENGTH ? cursorText : null;

  return { filters: { q, genre, language, yearFrom, yearTo, sort, cursor }, problems };
}

/** The filters as URL parameters. The search page and catalog use the same names. */
function filterParams(filters: SearchFilters): URLSearchParams {
  const params = new URLSearchParams();
  if (filters.q) params.set("q", filters.q);
  if (filters.genre) params.set("genre", filters.genre);
  if (filters.language) params.set("language", filters.language);
  if (filters.yearFrom !== null) params.set("year_from", String(filters.yearFrom));
  if (filters.yearTo !== null) params.set("year_to", String(filters.yearTo));
  if (filters.sort) params.set("sort", filters.sort);
  return params;
}

/** Query string for catalog `GET /v1/movies`. */
export function toCatalogQuery(filters: SearchFilters, limit = 24): string {
  const params = filterParams(filters);
  params.set("limit", String(limit));
  if (filters.cursor) params.set("cursor", filters.cursor);
  return params.toString();
}

/** Link to the first page of this search (no cursor). */
export function searchHref(filters: SearchFilters): string {
  const query = filterParams(filters).toString();
  return query ? `/search?${query}` : "/search";
}

/** Link to the next page of the same search. */
export function nextPageHref(filters: SearchFilters, nextCursor: string): string {
  const params = filterParams(filters);
  params.set("cursor", nextCursor);
  return `/search?${params.toString()}`;
}

export function hasAnyFilter(filters: SearchFilters): boolean {
  return Boolean(filters.q || filters.genre || filters.language || filters.yearFrom || filters.yearTo);
}

const COUNT = new Intl.NumberFormat("en-GB");

/**
 * Dropdown options with counts, only for values that have films: "Telugu (1,249)".
 * If catalog's lists didn't load, fall back to our built-in vocabulary (no counts) so the
 * filters still work.
 */
export function optionsWithCounts(
  counts: { code: string; label: string; count: number }[] | null,
  fallback: Option[],
): Option[] {
  if (counts === null) return fallback;
  return counts
    .filter((c) => c.count > 0)
    .map((c) => ({ code: c.code, label: `${c.label} (${COUNT.format(c.count)})` }));
}
