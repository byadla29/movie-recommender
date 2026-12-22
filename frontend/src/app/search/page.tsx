import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { DataCredit } from "@/components/movie/DataCredit";
import { MovieGrid } from "@/components/movie/MovieGrid";
import { SearchForm } from "@/components/movie/SearchForm";
import { getCatalogGenres, getCatalogLanguages, searchCatalog } from "@/lib/api/catalog.server";
import { requireSignedIn } from "@/lib/identity.server";
import {
  hasAnyFilter,
  nextPageHref,
  optionsWithCounts,
  parseSearchParams,
  searchHref,
  toCatalogQuery,
} from "@/lib/search";
import { GENRE_OPTIONS, LANGUAGE_OPTIONS, labelFor } from "@/lib/vocab";

export const metadata: Metadata = { title: "Search · Movie Discovery" };

/** Search and browse the catalog. Signed-in users only (docs/frontend-design.md §2). */
export default function SearchPage({ searchParams }: PageProps<"/search">) {
  return (
    <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-10 sm:px-6">
      <h1 className="text-2xl font-semibold tracking-tight">Search movies</h1>
      {/* The URL (search text, filters) is only known per request, so it streams in here. */}
      <Suspense fallback={<p role="status" className="mt-6">Loading…</p>}>
        <Search searchParams={searchParams} />
      </Suspense>
      <DataCredit />
    </main>
  );
}

async function Search({ searchParams }: Pick<PageProps<"/search">, "searchParams">) {
  await requireSignedIn();
  const { filters, problems } = parseSearchParams(await searchParams);

  // Three independent calls, made at the same time.
  const [genres, languages, results] = await Promise.all([
    getCatalogGenres(),
    getCatalogLanguages(),
    problems.length === 0 ? searchCatalog(toCatalogQuery(filters)) : Promise.resolve(null),
  ]);
  const genreOptions = optionsWithCounts(
    genres.ok ? genres.data.items.map((g) => ({ code: g.slug, label: g.name, count: g.movie_count })) : null,
    GENRE_OPTIONS,
  );
  const languageOptions = optionsWithCounts(
    languages.ok
      ? languages.data.items.map((l) => ({ code: l.code, label: labelFor(l.code), count: l.movie_count }))
      : null,
    LANGUAGE_OPTIONS,
  );

  return (
    <>
      <div className="mt-6">
        <SearchForm filters={filters} genreOptions={genreOptions} languageOptions={languageOptions} />
      </div>
      <section aria-labelledby="results-heading" className="mt-8">
        <h2 id="results-heading" className="mb-4 text-lg font-semibold">
          {hasAnyFilter(filters) ? "Results" : "Films with the most Wikipedia articles"}
        </h2>
        {problems.length > 0 ? (
          <ul role="alert" className="list-disc space-y-1 pl-5 text-red-700 dark:text-red-400">
            {problems.map((problem) => (
              <li key={problem}>{problem}</li>
            ))}
          </ul>
        ) : results && !results.ok ? (
          <p role="alert">
            {results.reason === "invalid"
              ? "Some of these filters weren't accepted. Please change them and search again."
              : "Search is temporarily unavailable. Please try again in a moment."}
          </p>
        ) : results && results.data.items.length === 0 ? (
          <p role="status">
            {filters.cursor
              ? "That was the last page."
              : "No films match. Try fewer filters or a different spelling."}
          </p>
        ) : results ? (
          <>
            <MovieGrid movies={results.data.items} label="Search results" />
            <nav aria-label="Pages" className="mt-8 flex items-center justify-between gap-4 text-sm">
              {/* Paging by position has no "page 3 of 20": the browser's Back button goes back. */}
              {filters.cursor ? (
                <Link href={searchHref(filters)} className="underline underline-offset-4">
                  First page
                </Link>
              ) : (
                <span />
              )}
              {results.data.next_cursor && (
                <Link
                  href={nextPageHref(filters, results.data.next_cursor)}
                  className="rounded-md border border-zinc-300 px-4 py-2 font-medium hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800"
                >
                  Next page
                </Link>
              )}
            </nav>
          </>
        ) : null}
      </section>
    </>
  );
}
