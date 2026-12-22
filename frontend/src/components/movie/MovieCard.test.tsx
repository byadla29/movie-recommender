import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import type { MovieSummary } from "@/lib/api/catalog";

import { MovieCard } from "./MovieCard";
import { MovieGrid } from "./MovieGrid";

afterEach(cleanup);

const BAAHUBALI: MovieSummary = {
  id: "c78a9e88-a25b-47d4-9ecb-d5598f73d997",
  title: "Baahubali: The Beginning",
  original_title: "బాహుబలి: ది బిగినింగ్",
  release_date: "2015-07-10",
  release_year: 2015,
  runtime_minutes: 129,
  original_language: "te",
  spoken_languages: ["te", "ta"],
  genres: ["action", "drama", "history"],
  poster_url: null,
  popularity: { value: 48, metric: "sitelinks", source: "wikidata", as_of: "2026-12-21T10:00:00Z" },
  rating: null,
};

describe("MovieCard", () => {
  it("is one link to the details page, named 'Title (Year)'", () => {
    render(<MovieCard movie={BAAHUBALI} />);

    const link = screen.getByRole("link", { name: "Baahubali: The Beginning (2015)" });
    expect(link.getAttribute("href")).toBe(`/movies/${BAAHUBALI.id}`);
  });

  it("marks the native title with its language", () => {
    render(<MovieCard movie={BAAHUBALI} />);

    expect(screen.getByText("బాహుబలి: ది బిగినింగ్").getAttribute("lang")).toBe("te");
  });

  it("shows year, language and at most two genres", () => {
    render(<MovieCard movie={BAAHUBALI} />);

    expect(screen.getByText("2015 · Telugu · Action, Drama")).toBeTruthy();
  });

  it("copes with a film that has no year, language, genres or native title", () => {
    const bare = { ...BAAHUBALI, release_year: null, original_language: null, genres: [], original_title: null };
    render(<MovieCard movie={bare} />);

    expect(screen.getByRole("link", { name: "Baahubali: The Beginning" })).toBeTruthy();
    expect(screen.queryByText(/·/)).toBeNull();
  });

  it("shows a placeholder poster with title, year and language, hidden from screen readers", () => {
    render(<MovieCard movie={BAAHUBALI} />);

    const poster = screen.getByTestId("poster-placeholder");
    expect(poster.getAttribute("aria-hidden")).toBe("true");
    expect(poster.textContent).toBe("Baahubali: The Beginning2015 · Telugu");
  });
});

describe("MovieGrid", () => {
  it("is a labelled list with one item per movie", () => {
    render(<MovieGrid movies={[BAAHUBALI, { ...BAAHUBALI, id: "other", title: "RRR" }]} label="Search results" />);

    expect(screen.getByRole("list", { name: "Search results" }).querySelectorAll("li")).toHaveLength(2);
  });
});
