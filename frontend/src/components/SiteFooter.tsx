import Link from "next/link";

/**
 * Bottom of every page: where the film facts come from. Wikidata's data is CC0 (no credit
 * required), but we say so, and link to the page that explains what the numbers mean.
 * Static (no per-request data), so it is part of every page's instant shell.
 */
export function SiteFooter() {
  return (
    <footer className="border-t border-zinc-200 dark:border-zinc-800">
      <p className="mx-auto w-full max-w-6xl px-4 py-4 text-xs text-zinc-600 sm:px-6 dark:text-zinc-400">
        Film facts from{" "}
        <a href="https://www.wikidata.org/" className="underline underline-offset-2" rel="noopener noreferrer">
          Wikidata
        </a>{" "}
        (
        <a
          href="https://creativecommons.org/publicdomain/zero/1.0/"
          className="underline underline-offset-2"
          rel="noopener noreferrer"
        >
          CC0
        </a>
        ) ·{" "}
        <Link href="/about/data" className="underline underline-offset-2">
          About the data
        </Link>{" "}
        · Discovery only: this app doesn&apos;t stream films.
      </p>
    </footer>
  );
}
