import { describe, expect, it } from "vitest";

import {
  hasAnyFilter,
  nextPageHref,
  optionsWithCounts,
  parseSearchParams,
  searchHref,
  toCatalogQuery,
} from "./search";

describe("parseSearchParams", () => {
  it("reads a full search from the URL", () => {
    const { filters, problems } = parseSearchParams({
      q: "  baahubali ",
      genre: "action",
      language: "te",
      year_from: "2010",
      year_to: "2020",
      sort: "popularity",
    });

    expect(problems).toEqual([]);
    expect(filters).toEqual({
      q: "baahubali",
      genre: "action",
      language: "te",
      yearFrom: 2010,
      yearTo: 2020,
      sort: "popularity",
      cursor: null,
    });
  });

  it("treats empty form fields as not set", () => {
    const { filters, problems } = parseSearchParams({ q: "", genre: "", language: "", year_from: "", sort: "" });

    expect(problems).toEqual([]);
    expect(hasAnyFilter(filters)).toBe(false);
  });

  it("keeps Telugu text as typed", () => {
    expect(parseSearchParams({ q: "బాహుబలి" }).filters.q).toBe("బాహుబలి");
  });

  it.each([
    [{ year_from: "abc" }, "“From year” must be a year between 1870 and 2100."],
    [{ year_to: "1500" }, "“To year” must be a year between 1870 and 2100."],
    [{ year_from: "2020", year_to: "2010" }, "“From year” must not be after “To year”."],
    [{ genre: "Science Fiction" }, "That genre or language isn't one we know."],
    [{ language: "telugu" }, "That genre or language isn't one we know."],
    [{ q: "x".repeat(101) }, "Search text can be at most 100 characters."],
  ])("reports %j instead of sending it to catalog", (raw, message) => {
    expect(parseSearchParams(raw).problems).toContain(message);
  });

  it("ignores an unknown sort, and 'best match' without search text", () => {
    expect(parseSearchParams({ sort: "rating" }).filters.sort).toBeNull();
    expect(parseSearchParams({ sort: "relevance" }).filters.sort).toBeNull();
    expect(parseSearchParams({ q: "rrr", sort: "relevance" }).filters.sort).toBe("relevance");
  });

  it("uses the first value when a parameter is repeated", () => {
    expect(parseSearchParams({ language: ["ta", "te"] }).filters.language).toBe("ta");
  });
});

describe("URLs", () => {
  const filters = parseSearchParams({ q: "rrr", language: "te", year_from: "2015" }).filters;

  it("builds catalog's query string, with a page size and the cursor", () => {
    expect(toCatalogQuery({ ...filters, cursor: "abc" })).toBe("q=rrr&language=te&year_from=2015&limit=24&cursor=abc");
  });

  it("links to the next page and back to the first page of the same search", () => {
    expect(nextPageHref(filters, "next123")).toBe("/search?q=rrr&language=te&year_from=2015&cursor=next123");
    expect(searchHref({ ...filters, cursor: "next123" })).toBe("/search?q=rrr&language=te&year_from=2015");
    expect(searchHref(parseSearchParams({}).filters)).toBe("/search");
  });
});

describe("optionsWithCounts", () => {
  it("shows only values with films, with readable counts", () => {
    const options = optionsWithCounts(
      [
        { code: "te", label: "Telugu (తెలుగు)", count: 1249 },
        { code: "kn", label: "Kannada", count: 0 },
      ],
      [],
    );

    expect(options).toEqual([{ code: "te", label: "Telugu (తెలుగు) (1,249)" }]);
  });

  it("falls back to the built-in list when catalog's list didn't load", () => {
    const fallback = [{ code: "te", label: "Telugu" }];

    expect(optionsWithCounts(null, fallback)).toBe(fallback);
  });
});
