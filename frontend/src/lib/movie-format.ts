/**
 * How movie facts are written on screen. Pure functions, so the wording is tested once and
 * used everywhere. Dates use a fixed locale and UTC, so server and tests always agree.
 */

import type { MovieSummary, Popularity } from "@/lib/api/catalog";

const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

/** "2015-07-10" (or a full timestamp) -> "10 Jul 2015". */
export function formatDate(isoDate: string): string {
  return DAY.format(new Date(isoDate.length === 10 ? `${isoDate}T00:00:00Z` : isoDate));
}

/** 129 -> "2 h 9 min", 45 -> "45 min", 120 -> "2 h". */
export function formatRuntime(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (hours === 0) return `${rest} min`;
  return rest === 0 ? `${hours} h` : `${hours} h ${rest} min`;
}

/** The exact day when known, otherwise just the year, otherwise nothing. */
export function releaseText(movie: Pick<MovieSummary, "release_date" | "release_year">): string | null {
  if (movie.release_date) return formatDate(movie.release_date);
  return movie.release_year === null ? null : String(movie.release_year);
}

/** "Baahubali: The Beginning (2015)": a card's accessible name. */
export function titleWithYear(movie: Pick<MovieSummary, "title" | "release_year">): string {
  return movie.release_year === null ? movie.title : `${movie.title} (${movie.release_year})`;
}

/**
 * Says exactly what the popularity number is (ADR 0002). Different sources measure
 * different things, so the number is never shown without its meaning.
 */
export function popularityText(popularity: Popularity): string {
  const value = Math.round(popularity.value).toLocaleString("en-GB");
  if (popularity.metric === "sitelinks") {
    return `Wikipedia articles about this film: ${value} (Wikidata, as of ${formatDate(popularity.as_of)})`;
  }
  if (popularity.source === "fixture") return `Made-up demo popularity: ${value}`;
  return `Popularity score: ${value} (${popularity.source}, as of ${formatDate(popularity.as_of)})`;
}

/** The native-script title, only when it adds something (it differs from the title). */
export function nativeTitle(movie: Pick<MovieSummary, "title" | "original_title">): string | null {
  return movie.original_title && movie.original_title !== movie.title ? movie.original_title : null;
}
