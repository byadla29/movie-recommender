# ADR 0002: Real movie data from Wikidata, not TMDB

- **Status:** Accepted (2026-12-19)
- **Deciders:** project owner
- **Supersedes:** the TMDB parts of `docs/dataset-strategy.md` §2.2 and implementation-plan step 3.5

## Context

Phase 3 needs a real catalog of about 5,000 films in Telugu, Hindi, Tamil and English. The plan
was to import them from the TMDB API. Before writing the importer, we read TMDB's API Terms
of Use (last updated 2023-10-20) in full. They say you must not:

> "Use the TMDB APIs or TMDB Content in connection with, including for training, a machine
> learning (ML) or artificial intelligence (AI) based Application."

Section 2 also lists "Training or validating a machine learning or artificial intelligence
system … using TMDB content" as **commercial use**, which needs a written agreement. Cached
data may not be kept for longer than 6 months.

This project is a recommendation system. Phase 4 ranks movies with preference matching and
content similarity. Phase 7 trains models such as collaborative filtering and embeddings.
Using TMDB data is at least arguably "in connection with" an ML-based application, and
CLAUDE.md requires us to respect dataset terms.

## Decision

1. **Wikidata is the source of real movie metadata.** Its structured data is **CC0**, so it
   can be used for any purpose, including ML, without attribution or a time limit.
   - Requests to its query service send a User-Agent with the owner's contact, as
     Wikimedia's policy requires. The contact comes from `.env` and is never committed.
2. **TMDB is not imported.** `tmdb` stays allowed in the schema, in case written permission
   is obtained later, but no code fetches from TMDB. The TMDB token in `.env` is unused.
3. **Wikidata's popularity signal is labelled honestly.** We store `sitelinks`, the number
   of Wikipedia language editions that have an article on the film. API responses include
   `metric: "sitelinks"`, so the UI can say exactly what the number is. It is not TMDB-style
   popularity and is never presented as such.
4. **Dates are only as precise as the data.** About half of the most-covered Telugu films
   are only dated to the year. `movies.release_year` holds the year, and `release_date` is
   set only when the exact day is known (migration 0003).

## Consequences

- **Gained:**
  - We can use the data for recommendation and ML (Phases 4–7) without licence risk.
  - Native-script titles (Telugu, Hindi, Tamil) are available, so Indic search gets real use.
  - IMDb ids are available, which link films to MovieLens ratings in Phase 4.
- **Lost:**
  - **No posters.** Film posters are copyrighted, so Wikidata rarely has them; the UI shows
    placeholders.
  - **No user ratings.** `rating` will be `null` for Wikidata films.
  - **Short overviews.** Wikidata descriptions are one-liners, such as "2015 film by
    S. S. Rajamouli". Longer Wikipedia text is CC BY-SA and is not used.
- **Data gaps:**
  - Release countries are rarely recorded for Indian films (5 of the top 50 Telugu films
    list India), so the "released in" country filter finds few of them. Revisit in Phase 4.
  - Popularity numbers from different sources (fictional fixtures vs Wikidata sitelinks)
    are different kinds of number. Sorting a mixed catalog by popularity compares them as if
    they were one scale. **Decided in step 3.5b:** the 30 fictional fixture movies were
    deleted from the local catalog before the first Wikidata import (owner's choice); the
    fixture file and `import-fixtures` stay for tests and demos on an empty database.
  - Only the original-language title is stored, so a film is found by its English or
    native-script title, not by a title in another Indian script.
  - Some Wikidata genre labels have no slug yet (they are counted and printed by every
    import), and production countries outside our vocabulary are dropped.
  - `sitelinks` changes slowly. A metric keeps its `as_of` date until its value changes,
    so `as_of` means "value unchanged since".

## Options considered

| Option | Why not chosen |
|---|---|
| TMDB, but only for display, never as recommendation input | The terms say "in connection with" an ML app, which may still cover us; data must be refreshed every 6 months |
| Ask TMDB for written permission | Possible later; it doesn't block progress now |
| Fictional data only | Doesn't teach real-world data problems; MovieLens alone has few Indian films |
| **Wikidata (chosen)** | Free licence for any use, good Indian-language coverage; trade-off: no posters or ratings |

TMDB's terms can change at any time, and this ADR records them as read on 2026-12-19. We are
not lawyers. If the project ever becomes public or commercial, get proper advice.
