/** Where the film facts come from. Wikidata's data is CC0 (no credit required), but we say so. */
export function DataCredit() {
  return (
    <p className="mt-12 border-t border-zinc-200 pt-4 text-xs text-zinc-600 dark:border-zinc-800 dark:text-zinc-400">
      Film facts from{" "}
      <a href="https://www.wikidata.org/" className="underline underline-offset-2" rel="noopener noreferrer">
        Wikidata
      </a>
      , available under{" "}
      <a
        href="https://creativecommons.org/publicdomain/zero/1.0/"
        className="underline underline-offset-2"
        rel="noopener noreferrer"
      >
        CC0
      </a>
      . No posters or ratings: Wikidata doesn&apos;t have them. This app is for discovery only; it doesn&apos;t
      stream films.
    </p>
  );
}
