import { describe, expect, it } from "vitest";

import { fnv1a, POSTER_PALETTE, posterColours } from "./poster";

describe("fnv1a", () => {
  it("matches the published FNV-1a 32-bit test values", () => {
    expect(fnv1a("")).toBe(0x811c9dc5);
    expect(fnv1a("a")).toBe(0xe40c292c);
    expect(fnv1a("ab")).toBe(0x4d2505ca); // 1294271946 -> 1294271946 % 8 = 2
  });
});

describe("posterColours", () => {
  it("always gives the same film the same colours", () => {
    const id = "c78a9e88-a25b-47d4-9ecb-d5598f73d997";
    expect(posterColours(id)).toBe(posterColours(id));
    expect(POSTER_PALETTE).toContain(posterColours(id));
  });

  it("spreads many films over the whole palette", () => {
    const used = new Set(
      Array.from({ length: 200 }, (_, i) => posterColours(`00000000-0000-4000-8000-${String(i).padStart(12, "0")}`)),
    );
    expect(used.size).toBe(POSTER_PALETTE.length);
  });
});
