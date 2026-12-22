import Form from "next/form";

import { MAX_YEAR, MIN_YEAR, type SearchFilters, SORT_OPTIONS } from "@/lib/search";
import type { Option } from "@/lib/vocab";

const field = "rounded-md border border-zinc-300 bg-transparent px-3 py-2 dark:border-zinc-700";

/**
 * The search box and filters. A GET form: submitting changes the URL (/search?q=...), so it
 * works without JavaScript; with JavaScript, Next.js navigates without a full page reload.
 * Presentational: options and current values come in as props.
 */
export function SearchForm({
  filters,
  genreOptions,
  languageOptions,
}: {
  filters: SearchFilters;
  genreOptions: Option[];
  languageOptions: Option[];
}) {
  return (
    // key: a new search remounts the form, so its fields always show the current URL.
    <Form action="/search" key={JSON.stringify(filters)} role="search" aria-label="Movies" className="space-y-4">
      <div className="flex gap-2">
        <label htmlFor="q" className="sr-only">
          Search by title
        </label>
        <input
          id="q"
          name="q"
          type="search"
          defaultValue={filters.q ?? ""}
          maxLength={100}
          placeholder="Search by title, e.g. Baahubali or బాహుబలి"
          className={`${field} min-w-0 flex-1`}
        />
        <button
          type="submit"
          className="rounded-md bg-zinc-900 px-4 py-2 font-medium text-white hover:bg-zinc-700 focus-visible:outline-2 focus-visible:outline-offset-2 dark:bg-zinc-100 dark:text-zinc-900 dark:hover:bg-zinc-300"
        >
          Search
        </button>
      </div>

      <fieldset className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-5">
        <legend className="sr-only">Filters</legend>
        <label className="flex flex-col gap-1">
          Genre
          <select name="genre" defaultValue={filters.genre ?? ""} className={field}>
            <option value="">Any genre</option>
            {genreOptions.map((o) => (
              <option key={o.code} value={o.code}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1">
          Original language
          <select name="language" defaultValue={filters.language ?? ""} className={field}>
            <option value="">Any language</option>
            {languageOptions.map((o) => (
              <option key={o.code} value={o.code}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1">
          From year
          <input
            name="year_from"
            type="number"
            inputMode="numeric"
            min={MIN_YEAR}
            max={MAX_YEAR}
            defaultValue={filters.yearFrom ?? ""}
            className={field}
          />
        </label>
        <label className="flex flex-col gap-1">
          To year
          <input
            name="year_to"
            type="number"
            inputMode="numeric"
            min={MIN_YEAR}
            max={MAX_YEAR}
            defaultValue={filters.yearTo ?? ""}
            className={field}
          />
        </label>
        <label className="flex flex-col gap-1">
          Sort
          <select name="sort" defaultValue={filters.sort ?? ""} className={field}>
            <option value="">Default</option>
            {SORT_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
      </fieldset>
    </Form>
  );
}
