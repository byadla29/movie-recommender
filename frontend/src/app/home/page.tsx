import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { MovieRow } from "@/components/movie/MovieRow";
import { PreferencesSummary } from "@/components/PreferencesSummary";
import { searchCatalog } from "@/lib/api/catalog.server";
import { getMyPreferencesAsCurrentUser } from "@/lib/api/user-service.server";
import { type HomeRow, homeRows } from "@/lib/home-rows";

export const metadata: Metadata = { title: "Home · Movie Discovery" };

/**
 * Home for signed-in users: rows of films in your languages (labelled for what they are),
 * then your preferences. Personalized recommendation rows replace these in Phase 4.
 */
export default function HomePage() {
  return (
    <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-12 sm:px-6">
      <h1 className="text-2xl font-semibold tracking-tight">Your home</h1>
      <Suspense fallback={<p role="status" className="mt-6">Loading your home…</p>}>
        <Home />
      </Suspense>
    </main>
  );
}

async function Home() {
  // Signed out → redirected to /sign-in inside this call (and back here afterwards).
  const preferences = await getMyPreferencesAsCurrentUser();
  // New users haven't onboarded yet: send them to choose their preferences first.
  if (!preferences.ok && preferences.reason === "not_found") redirect("/onboarding");

  // Without preferences (user-service down) we still show the all-films row.
  const rows = homeRows(preferences.ok ? preferences.data : null);
  return (
    <>
      <p className="mt-2 max-w-3xl text-sm text-zinc-700 dark:text-zinc-300">
        Until recommendations arrive, these rows are ordered by how many Wikipedia language editions have an
        article about each film. That measures worldwide attention, not what people near you watch.{" "}
        <Link href="/about/data" className="font-medium underline underline-offset-4">
          About the data
        </Link>
      </p>
      {/* Each row loads on its own, at the same time as the others; one failing row
          doesn't stop the rest. */}
      {rows.map((row) => (
        <Suspense key={row.key} fallback={<RowPlaceholder title={row.title} />}>
          <PopularRow row={row} />
        </Suspense>
      ))}
      <section aria-labelledby="prefs-heading" className="mt-12 max-w-3xl">
        <div className="flex items-baseline justify-between gap-4">
          <h2 id="prefs-heading" className="text-lg font-semibold">
            Your preferences
          </h2>
          <Link href="/onboarding" className="text-sm font-medium underline underline-offset-4">
            Edit
          </Link>
        </div>
        <PreferencesSummary result={preferences} />
      </section>
    </>
  );
}

async function PopularRow({ row }: { row: HomeRow }) {
  const result = await searchCatalog(row.query);
  if (!result.ok) {
    return (
      <section className="mt-10">
        <h2 className="text-lg font-semibold">{row.title}</h2>
        <p role="alert" className="mt-3 text-sm">
          This row couldn&apos;t load right now. Please try again in a moment.
        </p>
      </section>
    );
  }
  if (result.data.items.length === 0) {
    // e.g. you chose Kannada: the catalog only has Telugu, Hindi, Tamil and English films so far.
    return (
      <section className="mt-10">
        <h2 className="text-lg font-semibold">{row.title}</h2>
        <p className="mt-3 text-sm">No films in this language in our catalog yet.</p>
      </section>
    );
  }
  return <MovieRow id={row.key} title={row.title} movies={result.data.items} moreHref={row.moreHref} />;
}

function RowPlaceholder({ title }: { title: string }) {
  return (
    <section className="mt-10">
      <h2 className="text-lg font-semibold">{title}</h2>
      <p role="status" className="mt-3 text-sm">
        Loading…
      </p>
    </section>
  );
}
