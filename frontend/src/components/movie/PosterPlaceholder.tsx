import { posterColours } from "@/lib/poster";

/**
 * Stand-in for a poster. Wikidata has no posters (they are copyrighted; ADR 0002), so every
 * film gets a stable colour (picked from its id) with its title, year and language on it.
 * Decorative: the same facts are in the text next to it, so screen readers skip this.
 */
export function PosterPlaceholder({
  id,
  title,
  year = null,
  language = null,
  large = false,
}: {
  id: string;
  title: string;
  year?: number | null;
  language?: string | null;
  large?: boolean;
}) {
  const footer = [year === null ? null : String(year), language].filter(Boolean).join(" · ");
  return (
    <div
      aria-hidden="true"
      data-testid="poster-placeholder"
      className={`flex aspect-[2/3] w-full flex-col justify-between overflow-hidden rounded-md bg-gradient-to-br p-3 ${posterColours(id)}`}
    >
      <span className={`line-clamp-5 font-semibold leading-snug ${large ? "text-2xl" : "text-sm"}`}>{title}</span>
      {footer && <span className={`opacity-80 ${large ? "text-base" : "text-xs"}`}>{footer}</span>}
    </div>
  );
}
