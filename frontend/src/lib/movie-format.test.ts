import { describe, expect, it } from "vitest";

import { formatDate, formatRuntime, nativeTitle, popularityText, releaseText, titleWithYear } from "./movie-format";

describe("movie formatting", () => {
  it.each([
    [129, "2 h 9 min"],
    [45, "45 min"],
    [120, "2 h"],
    [60, "1 h"],
  ])("runtime %i minutes reads as %s", (minutes, text) => {
    expect(formatRuntime(minutes)).toBe(text);
  });

  it("shows the exact day when known, else only the year, else nothing", () => {
    expect(releaseText({ release_date: "2015-07-10", release_year: 2015 })).toBe("10 Jul 2015");
    expect(releaseText({ release_date: null, release_year: 1999 })).toBe("1999");
    expect(releaseText({ release_date: null, release_year: null })).toBeNull();
  });

  it("formats timestamps in UTC, so a late-evening time never shifts the day", () => {
    expect(formatDate("2026-12-22T23:59:00Z")).toBe("22 Dec 2026");
  });

  it("names cards 'Title (Year)'", () => {
    expect(titleWithYear({ title: "RRR", release_year: 2022 })).toBe("RRR (2022)");
    expect(titleWithYear({ title: "Untitled", release_year: null })).toBe("Untitled");
  });

  it("shows the native title only when it differs", () => {
    expect(nativeTitle({ title: "Dangal", original_title: "दंगल" })).toBe("दंगल");
    expect(nativeTitle({ title: "Titanic", original_title: "Titanic" })).toBeNull();
    expect(nativeTitle({ title: "Titanic", original_title: null })).toBeNull();
  });

  it("always says what a popularity number means", () => {
    const asOf = "2026-12-21T10:00:00Z";

    expect(popularityText({ value: 48, metric: "sitelinks", source: "wikidata", as_of: asOf })).toBe(
      "Wikipedia articles about this film: 48 (Wikidata, as of 21 Dec 2026)",
    );
    expect(popularityText({ value: 87.6, metric: "popularity", source: "fixture", as_of: asOf })).toBe(
      "Made-up demo popularity: 88",
    );
  });
});
