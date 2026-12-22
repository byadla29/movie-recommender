/**
 * Placeholder "posters": a stable colour per film, picked from its id.
 *
 * We have no poster images (posters are copyrighted; Wikidata has none - ADR 0002), so each
 * film gets one of a few calm colour schemes instead. The id is hashed with FNV-1a, a tiny
 * non-cryptographic hash: the same id always gives the same number, and different ids
 * spread evenly over the palette. The id (not the title) is used because it never changes.
 *
 * Class names are written out in full because Tailwind only ships classes it can find
 * as complete strings in the source code.
 */
export const POSTER_PALETTE = [
  "from-rose-200 to-rose-300 text-rose-950 dark:from-rose-900 dark:to-rose-800 dark:text-rose-50",
  "from-amber-200 to-amber-300 text-amber-950 dark:from-amber-900 dark:to-amber-800 dark:text-amber-50",
  "from-lime-200 to-lime-300 text-lime-950 dark:from-lime-900 dark:to-lime-800 dark:text-lime-50",
  "from-emerald-200 to-emerald-300 text-emerald-950 dark:from-emerald-900 dark:to-emerald-800 dark:text-emerald-50",
  "from-cyan-200 to-cyan-300 text-cyan-950 dark:from-cyan-900 dark:to-cyan-800 dark:text-cyan-50",
  "from-sky-200 to-sky-300 text-sky-950 dark:from-sky-900 dark:to-sky-800 dark:text-sky-50",
  "from-violet-200 to-violet-300 text-violet-950 dark:from-violet-900 dark:to-violet-800 dark:text-violet-50",
  "from-fuchsia-200 to-fuchsia-300 text-fuchsia-950 dark:from-fuchsia-900 dark:to-fuchsia-800 dark:text-fuchsia-50",
] as const;

/** 32-bit FNV-1a: start at 2166136261; for each character: XOR it in, multiply by 16777619. */
export function fnv1a(text: string): number {
  let hash = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193) >>> 0; // keep it an unsigned 32-bit number
  }
  return hash;
}

/** The colour classes for one film: always the same for the same id. */
export function posterColours(movieId: string): string {
  return POSTER_PALETTE[fnv1a(movieId) % POSTER_PALETTE.length];
}
