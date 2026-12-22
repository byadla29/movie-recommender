import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import type { MovieSummary } from "@/lib/api/catalog";

import { MovieRow } from "./MovieRow";

afterEach(cleanup);

const FILM: MovieSummary = {
  id: "c78a9e88-a25b-47d4-9ecb-d5598f73d997",
  title: "Baahubali: The Beginning",
  original_title: null,
  release_date: null,
  release_year: 2015,
  runtime_minutes: null,
  original_language: "te",
  spoken_languages: [],
  genres: [],
  poster_url: null,
  popularity: null,
  rating: null,
};

describe("MovieRow", () => {
  it("is a section named by its heading, with a list of cards and a See all link", () => {
    render(
      <MovieRow
        id="language-te"
        title="Telugu films with the most Wikipedia articles"
        movies={[FILM, { ...FILM, id: "other", title: "RRR" }]}
        moreHref="/search?language=te&sort=popularity"
      />,
    );

    const name = "Telugu films with the most Wikipedia articles";
    expect(screen.getByRole("region", { name })).toBeTruthy();
    expect(screen.getByRole("list", { name }).querySelectorAll("li")).toHaveLength(2);
    // The link's name says WHICH list, so it makes sense out of context (screen-reader link lists).
    const more = screen.getByRole("link", { name: `See all: ${name}` });
    expect(more.getAttribute("href")).toBe("/search?language=te&sort=popularity");
  });
});
