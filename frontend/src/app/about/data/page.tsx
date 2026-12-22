import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = { title: "About the data · Movie Discovery" };

const LINK = "font-medium underline underline-offset-4";

/**
 * Public page: where the film facts come from, what the numbers mean, and what we don't have.
 * Fully static (no per-request data), so it is prerendered and works for everyone.
 */
export default function AboutDataPage() {
  return (
    <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-12 sm:px-6">
      <h1 className="text-3xl font-semibold tracking-tight">About the data</h1>
      <p className="mt-4 text-lg text-zinc-700 dark:text-zinc-300">
        What this app knows about films, where it comes from, and what it doesn&apos;t know.
      </p>

      <section aria-labelledby="source" className="mt-10 space-y-3">
        <h2 id="source" className="text-xl font-semibold">
          Where the film facts come from
        </h2>
        <p>
          Titles (including titles in their own script, like తెలుగు or हिन्दी), years, languages, genres, runtimes
          and short descriptions come from{" "}
          <a href="https://www.wikidata.org/" className={LINK} rel="noopener noreferrer">
            Wikidata
          </a>
          , the free knowledge base that Wikipedia also uses. Its data is released under{" "}
          <a href="https://creativecommons.org/publicdomain/zero/1.0/" className={LINK} rel="noopener noreferrer">
            CC0
          </a>{" "}
          (no rights reserved), which allows every use, including the recommendation research this project does.
        </p>
        <p>
          The catalog holds about 4,900 films: roughly the 1,250 most-written-about films in each of Telugu, Hindi,
          Tamil and English, imported in December 2026. Films in other languages aren&apos;t in it yet.
        </p>
      </section>

      <section aria-labelledby="popularity" className="mt-10 space-y-3">
        <h2 id="popularity" className="text-xl font-semibold">
          What &ldquo;Wikipedia articles&rdquo; means
        </h2>
        <p>
          Wherever a list is ordered by popularity, the number used is <strong>how many Wikipedia language
          editions have an article about the film</strong>. For example, <em>Baahubali: The Beginning</em> has
          articles in 48 Wikipedias. Across the whole catalog the numbers run from 3 to 139, and half the films
          have 9 or fewer.
        </p>
        <p>It is a stand-in for popularity, not a measure of it:</p>
        <ul className="list-disc space-y-1 pl-6">
          <li>It shows worldwide attention, not how many people watched a film.</li>
          <li>
            It isn&apos;t regional. A row on your home page is never &ldquo;popular in India&rdquo; or &ldquo;popular
            near you&rdquo;; we don&apos;t have that information.
          </li>
          <li>It changes slowly and favours older, internationally known films over recent hits.</li>
        </ul>
        <p>That&apos;s why every such list says &ldquo;most Wikipedia articles&rdquo; rather than &ldquo;most popular&rdquo;.</p>
      </section>

      <section aria-labelledby="missing" className="mt-10 space-y-3">
        <h2 id="missing" className="text-xl font-semibold">
          What we don&apos;t have
        </h2>
        <ul className="list-disc space-y-1 pl-6">
          <li>
            <strong>Posters.</strong> Posters are copyrighted and Wikidata doesn&apos;t include them. Each film gets a
            coloured card with its title instead.
          </li>
          <li>
            <strong>Ratings and reviews.</strong> Wikidata has none, so films aren&apos;t rated here.
          </li>
          <li>
            <strong>Complete details.</strong> Some films, especially older regional ones, have no runtime or only a
            release year. Genres are matched to our list as closely as possible, and some don&apos;t fit any of ours.
          </li>
          <li>
            <strong>The films themselves.</strong> This app is for discovering films; it doesn&apos;t stream or host
            them.
          </li>
        </ul>
      </section>

      <section aria-labelledby="not-used" className="mt-10 space-y-3">
        <h2 id="not-used" className="text-xl font-semibold">
          Sources we chose not to use
        </h2>
        <p>
          Some popular film databases have posters and ratings, but their terms don&apos;t allow their data to be used
          for training or evaluating recommendation models, which is what this project is for. We only use data
          whose licence allows that.
        </p>
        <p>
          Automated tests use a small set of made-up films. They are never shown as real films and never used as
          evidence that recommendations work.
        </p>
      </section>

      <p className="mt-12 text-sm text-zinc-600 dark:text-zinc-400">
        Your own information (your region, languages, genres and watchlist) is described on your{" "}
        <Link href="/settings" className="underline underline-offset-4">
          settings page
        </Link>
        , where you can change or delete it.
      </p>
    </main>
  );
}
