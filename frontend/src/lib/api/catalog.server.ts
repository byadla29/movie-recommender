import "server-only";

import { connection } from "next/server";

import { getServiceUrls } from "@/lib/config";

import {
  batchGetMovies,
  type CatalogResult,
  getGenres,
  getLanguages,
  getMovie,
  searchMovies,
} from "./catalog";

/**
 * catalog-service calls with the real service URL. `server-only` keeps this out of browser
 * code: the browser never talks to catalog directly (docs/architecture.md §4).
 */
async function call<T>(
  operation: string,
  run: (baseUrl: string) => Promise<CatalogResult<T>>,
  expected: ReadonlyArray<string> = [],
): Promise<CatalogResult<T>> {
  // Only for a real visit, never in a background pre-render (same reason as user-service).
  await connection();
  const result = await run(getServiceUrls()["catalog-service"]);
  if (!result.ok && !expected.includes(result.reason)) {
    // Operational log: what failed and how. No search text: it can be personal.
    console.warn(
      JSON.stringify({ level: "warn", message: "catalog-service call failed", operation, reason: result.reason, status: result.status }),
    );
  }
  return result;
}

export function searchCatalog(query: string) {
  return call("search_movies", (url) => searchMovies(url, query), ["invalid"]);
}

export function getCatalogMovie(id: string) {
  return call("get_movie", (url) => getMovie(url, id), ["not_found"]);
}

export function getCatalogGenres() {
  return call("get_genres", getGenres);
}

export function getCatalogLanguages() {
  return call("get_languages", getLanguages);
}

export function getCatalogMoviesByIds(ids: string[]) {
  return call("batch_get_movies", (url) => batchGetMovies(url, ids));
}
