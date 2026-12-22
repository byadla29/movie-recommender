import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { WatchlistState } from "@/lib/watchlist";

import { WatchlistButton } from "./WatchlistButton";

afterEach(cleanup);

const ID = "c78a9e88-a25b-47d4-9ecb-d5598f73d997";

describe("WatchlistButton", () => {
  it("offers 'Add' for a film that isn't saved, and sends the right form", async () => {
    const action = vi.fn(async (_s: WatchlistState, data: FormData): Promise<WatchlistState> => {
      expect(data.get("movie_id")).toBe(ID);
      expect(data.get("saved")).toBe("true");
      return { saved: true, error: null };
    });
    render(<WatchlistButton action={action} movieId={ID} initialSaved={false} />);

    fireEvent.click(screen.getByRole("button", { name: "Add to watchlist" }));

    expect(await screen.findByRole("button", { name: "Remove from watchlist" })).toBeDefined();
    expect(screen.getByRole("status").textContent).toBe("✓ In your watchlist");
    expect(action).toHaveBeenCalledOnce();
  });

  it("shows the error and keeps the old state when saving fails", async () => {
    const action = vi.fn(async (): Promise<WatchlistState> => ({ saved: false, error: "Nothing was saved." }));
    render(<WatchlistButton action={action} movieId={ID} initialSaved={false} />);

    fireEvent.click(screen.getByRole("button", { name: "Add to watchlist" }));

    expect((await screen.findByRole("alert")).textContent).toBe("Nothing was saved.");
    expect(screen.getByRole("button", { name: "Add to watchlist" })).toBeDefined();
  });
});
