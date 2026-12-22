import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import AboutDataPage from "@/app/about/data/page";

import { SiteFooter } from "./SiteFooter";

afterEach(cleanup);

describe("SiteFooter", () => {
  it("credits Wikidata (CC0) and links to the data page", () => {
    render(<SiteFooter />);

    expect(screen.getByRole("link", { name: "Wikidata" }).getAttribute("href")).toBe("https://www.wikidata.org/");
    expect(screen.getByRole("link", { name: "CC0" }).getAttribute("href")).toMatch(/creativecommons\.org/);
    expect(screen.getByRole("link", { name: "About the data" }).getAttribute("href")).toBe("/about/data");
  });
});

describe("/about/data", () => {
  it("explains the source, the popularity stand-in and what is missing", () => {
    render(<AboutDataPage />);

    for (const heading of [
      "Where the film facts come from",
      "What “Wikipedia articles” means",
      "What we don't have",
      "Sources we chose not to use",
    ]) {
      expect(screen.getByRole("heading", { level: 2, name: heading })).toBeTruthy();
    }
    expect(screen.getByText(/isn't regional/)).toBeTruthy();
    expect(screen.getByText(/Posters\./)).toBeTruthy();
  });
});
