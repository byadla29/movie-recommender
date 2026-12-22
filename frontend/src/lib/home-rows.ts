/**
 * Which rows the Home page shows, and how each is labelled.
 *
 * Phase 3 has no recommendations yet (Phase 4), so each row is a plain catalog query: films in
 * one of your languages, ordered by Wikipedia article count. The label says exactly that. It
 * is NOT "popular in India": we have no regional viewing data, and CLAUDE.md asks for proxies
 * to be labelled honestly. Phase 4 replaces these rows with recommendation-service.
 */
import type { Preferences } from "./api/user-service";
import { type SearchFilters, searchHref, toCatalogQuery } from "./search";
import { languageName } from "./vocab";

export const MAX_LANGUAGE_ROWS = 3; // bounded: at most 3 + 1 catalog calls per Home visit
export const ROW_LENGTH = 12;

export interface HomeRow {
  key: string;
  title: string;
  /** Query string for catalog `GET /v1/movies`. */
  query: string;
  /** The same list on the search page, where it can be paged and filtered. */
  moreHref: string;
}

const NO_FILTERS: SearchFilters = {
  q: null,
  genre: null,
  language: null,
  yearFrom: null,
  yearTo: null,
  sort: "popularity",
  cursor: null,
};

function row(key: string, title: string, filters: SearchFilters): HomeRow {
  return { key, title, query: toCatalogQuery(filters, ROW_LENGTH), moreHref: searchHref(filters) };
}

/** One row per chosen language (in your order, at most 3), then one for all films. */
export function homeRows(preferences: Preferences | null): HomeRow[] {
  const languages = preferences
    ? [...preferences.languages].sort((a, b) => a.rank - b.rank).slice(0, MAX_LANGUAGE_ROWS)
    : [];
  return [
    ...languages.map(({ code }) =>
      row(`language-${code}`, `${languageName(code)} films with the most Wikipedia articles`, {
        ...NO_FILTERS,
        language: code,
      }),
    ),
    row("all", "All films with the most Wikipedia articles", NO_FILTERS),
  ];
}
