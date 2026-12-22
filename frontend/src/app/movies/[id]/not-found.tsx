import Link from "next/link";

/** Shown for a movie id the catalog doesn't have (or that can't be an id at all). */
export default function MovieNotFound() {
  return (
    <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-12 sm:px-6">
      <h1 className="text-2xl font-semibold tracking-tight">Film not found</h1>
      <p className="mt-4">We couldn&apos;t find that film. It may have been removed from the catalog.</p>
      <Link href="/search" className="mt-6 inline-block underline underline-offset-4">
        Search movies
      </Link>
    </main>
  );
}
