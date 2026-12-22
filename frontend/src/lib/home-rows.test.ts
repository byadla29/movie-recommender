import { describe, expect, it } from "vitest";

import type { Preferences } from "./api/user-service";
import { homeRows, MAX_LANGUAGE_ROWS } from "./home-rows";

function prefs(languages: [string, number][]): Preferences {
  return {
    country_code: "IN",
    region_code: null,
    languages: languages.map(([code, rank]) => ({ code, rank })),
    genres: [],
    onboarded_at: "t",
    updated_at: "t",
  };
}

describe("homeRows", () => {
  it("makes one row per language in YOUR order, then all films", () => {
    // stored out of order on purpose: rank decides, not array position
    const rows = homeRows(prefs([["en", 2], ["te", 1]]));

    expect(rows.map((r) => r.key)).toEqual(["language-te", "language-en", "all"]);
    expect(rows[0].title).toBe("Telugu films with the most Wikipedia articles");
    expect(rows[2].title).toBe("All films with the most Wikipedia articles");
  });

  it("never claims regional popularity", () => {
    for (const row of homeRows(prefs([["te", 1]]))) {
      expect(row.title).not.toMatch(/popular|India|near you|region/i);
      expect(row.title).toMatch(/Wikipedia articles/);
    }
  });

  it("asks catalog for 12 films by popularity, filtered by language", () => {
    const [telugu, all] = homeRows(prefs([["te", 1]]));

    expect(telugu.query).toBe("language=te&sort=popularity&limit=12");
    expect(all.query).toBe("sort=popularity&limit=12");
    expect(telugu.moreHref).toBe("/search?language=te&sort=popularity");
  });

  it("caps language rows at 3, keeping the top-ranked ones", () => {
    const rows = homeRows(prefs([["te", 1], ["en", 2], ["hi", 3], ["ta", 4], ["kn", 5]]));

    expect(rows).toHaveLength(MAX_LANGUAGE_ROWS + 1);
    expect(rows.map((r) => r.key)).toEqual(["language-te", "language-en", "language-hi", "all"]);
  });

  it("shows only the all-films row when preferences are unknown", () => {
    expect(homeRows(null).map((r) => r.key)).toEqual(["all"]);
  });
});
