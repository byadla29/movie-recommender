# API Contracts (v1 draft)

Status: **Phase 0 draft — awaiting approval** · Last updated: 2026-11-18

Human-readable summary. The machine-readable source of truth will be the OpenAPI files in
`contracts/openapi/` generated from code starting in Phase 1.

## 0. Conventions

- Base path `/v1`. JSON only. `snake_case` fields. Timestamps RFC 3339 UTC.
- Auth: `Authorization: Bearer <JWT>` for 🔒 endpoints. 🔑 = internal service token.
- `/v1/me/...` endpoints derive the user from the token — no user IDs in URLs.
- Pagination: `?limit=` (default 20, max 100) and opaque `?cursor=`; responses include
  `next_cursor` (null at end). Keyset pagination — stable under inserts, O(log n) per page.
- Errors: RFC 9457 problem details:

```json
{ "type": "https://errors.movie-reco.local/validation", "title": "Invalid request",
  "status": 422, "detail": "languages must contain at least 1 item",
  "instance": "/v1/me/preferences", "request_id": "6f1c…" }
```

- Every service: `GET /health` (process alive) and `GET /ready` (DB reachable, migrations at head).

## 1. user-service

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/v1/me/preferences` | 🔒 | Get preferences; 404 if not onboarded |
| PUT | `/v1/me/preferences` | 🔒 | Create/replace preferences (idempotent upsert; creates user row on first call) |
| GET | `/v1/me/consents` | 🔒 | List consents |
| PUT | `/v1/me/consents/{purpose}` | 🔒 | Grant/withdraw |
| GET | `/v1/me/watchlist` | 🔒 | Paginated watchlist (movie IDs + added_at) |
| PUT | `/v1/me/watchlist/{movie_id}` | 🔒 | Add (idempotent; 201 created, 200 already present) |
| DELETE | `/v1/me/watchlist/{movie_id}` | 🔒 | Remove (idempotent; 204) |
| GET | `/v1/me/watchlist/contains?movie_ids=a,b` | 🔒 | Membership check for card badges (≤100 IDs) |
| DELETE | `/v1/me` | 🔒 | Delete profile and all user-service data |

```http
PUT /v1/me/preferences
{
  "country_code": "IN",
  "region_code": "IN-AP",
  "languages": ["te", "en"],          // ordered; 1..10; ISO 639-1
  "genres": ["thriller", "drama"]     // 0..5; slugs from contracts/vocab/genres.v1.json
}
→ 200
{
  "country_code": "IN", "region_code": "IN-AP",
  "languages": [{"code": "te", "rank": 1}, {"code": "en", "rank": 2}],
  "genres": ["drama", "thriller"],
  "onboarded_at": "2026-11-20T10:02:11Z", "updated_at": "2026-11-20T10:02:11Z"
}
```

Validation: `region_code` must start with `country_code + "-"`; unknown language/genre → 422.

**Implemented (step 2.4):** `GET`/`PUT /v1/me/preferences`.
- Order of checks: token (401/503) → shape (Pydantic; 422) → vocabulary rules (domain; 422)
  → database write in one transaction. A rejected PUT changes nothing.
- 422 body: `errors: [{"loc": ["body","languages",1], "msg": "Not a supported value",
  "type": "unknown_code"}]`; types: Pydantic's own, `unknown_code`, `duplicate`,
  `region_not_in_country`. Messages never echo submitted values.
- Unknown body fields are rejected (`extra="forbid"`), so a client cannot name another user.
- PUT replaces everything (omitted `region_code`/`genres` are cleared); `genres` returned
  sorted; `onboarded_at` keeps its first value.
- `AUTH_ISSUER` unset → every `/v1/me/*` call returns 503 "Authentication is not configured".

**Implemented (step 2.5):** consents and account deletion.

```http
GET /v1/me/consents
→ 200 { "consents": [ {"purpose": "personalization_tracking", "granted": false, "updated_at": null} ] }

PUT /v1/me/consents/personalization_tracking   { "granted": true }
→ 200 { "purpose": "personalization_tracking", "granted": true, "updated_at": "2026-11-20T…Z" }

DELETE /v1/me
→ 204 (no body; also 204 if already deleted)
```
- `updated_at: null` = never answered (treated as not granted). Unknown purpose → 422.
- `granted` must be JSON `true`/`false`; `"yes"`, `"true"` or `1` → 422.
- Error responses reference one shared `#/components/schemas/Problem` in the OpenAPI file.

```http
GET /v1/me/watchlist?limit=2
→ 200 { "items": [ {"movie_id": "0b6c…", "added_at": "…"}, {"movie_id": "91aa…", "added_at": "…"} ],
        "next_cursor": "eyJhIjoi…" }
```

**Watchlist as built (step 3.6).**
- `PUT /v1/me/watchlist/{movie_id}` → **201** `{"movie_id", "added_at"}` when added, **200**
  with the same body (first `added_at` kept) when already there. A new movie is confirmed
  with catalog first: unknown → **404**; catalog unreachable or no answer within 1.5 s →
  **503** with `Retry-After: 5`, nothing stored; 1,000 items already → **409**. An
  already-saved movie never calls catalog. Works before onboarding (creates the user row).
- `DELETE /v1/me/watchlist/{movie_id}` → **204** always (never calls catalog).
- `GET /v1/me/watchlist?limit=1..100 (default 20)&cursor=` → newest first; `next_cursor` is
  `null` on the last page. A malformed cursor → 422.
- `GET /v1/me/watchlist/contains?movie_ids=a,b` → `{"movie_ids": [...]}`: the asked ids that
  are saved, in the order asked. 1–100 distinct UUIDs (duplicates ignored), else 422.
- Reading (list, contains) never creates a user row. A movie later dropped from the catalog
  stays in the list; the UI (step 3.8) shows it as unavailable.

## 2. catalog-service

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/v1/movies` | public | Search/browse: `q`, `genre`, `language`, `country`, `year_from`, `year_to`, `sort=relevance\|popularity\|release_date\|rating`, `limit`, `cursor` ✅ built (step 3.4) |
| GET | `/v1/movies/{id}` | public | Movie details ✅ built (step 3.3) |
| POST | `/v1/movies/batch-get` | public | Body `{"ids": [...]}` (1–100) → movies in requested order, `missing` list ✅ |
| GET | `/v1/genres` | public | All genres with movie counts (0 allowed), by name ✅ |
| GET | `/v1/languages` | public | Original languages present in the catalog with counts, most common first ✅ |
| GET | `/v1/internal/movie-features` | 🔑 | Feature export: `updated_since`, `cursor`, `limit≤1000` |

**As built (step 3.3).** Rules shared by every movie response:
- Genres and languages are **codes** (`"te"`, `"science-fiction"`); names come from the
  vocabulary (the frontend has a copy; `/v1/genres` and `/v1/languages` include names too).
- `popularity` and `rating` always carry `source` and `as_of`, or are `null`. Source order:
  `tmdb`, then `fixture` (= fictional demo data, must be labelled as such). A rating's mean and
  count come from the **same** source; a mean from 0 votes is not shown. MovieLens numbers
  are not shown (other scale; Phase 4 decides).
- `poster_url` is built at read time from a relative path: `w342` on cards (batch-get),
  `w500` on details; `null` when there is no poster (all fixture movies).
- Adult titles are treated as nonexistent (404 / listed in `missing` / not counted).
- batch-get is a read sent as POST (100 ids don't fit nicely in a URL): safe to retry.
  Duplicate ids are returned once. Any number of ids costs 6 SQL queries (no N+1).
- Errors: unknown id → 404 problem+json; malformed id, empty/over-100 list or unknown body
  field → 422 with `errors[].loc`.

```http
GET /v1/movies/09803407-d310-4add-a0b4-7adfdaedca35
→ 200
{ "id": "09803407-…", "title": "The Lantern Keeper", "original_title": "Deepam Kaavali",
  "release_date": "2021-03-12", "runtime_minutes": 148, "original_language": "te",
  "spoken_languages": ["te"], "genres": ["drama", "family"], "poster_url": null,
  "popularity": {"value": 41.2, "source": "fixture", "as_of": "2026-11-20T00:00:00Z"},
  "rating": {"mean": 7.8, "count": 1840, "source": "fixture", "as_of": "2026-11-20T00:00:00Z"},
  "overview": "A retired lighthouse keeper…", "production_countries": ["IN"],
  "releases": [{"country": "IN", "release_date": "2021-03-12"},
               {"country": "US", "release_date": "2021-03-13"}],
  "external_ids": {"fixture": "fx-001"}, "updated_at": "2026-11-20T21:54:07.152729Z" }

POST /v1/movies/batch-get   {"ids": ["09803407-…", "00000000-0000-4000-8000-000000000000"]}
→ 200 { "items": [ { …card fields only… } ], "missing": ["00000000-0000-4000-8000-000000000000"] }

GET /v1/languages
→ 200 { "items": [ {"code": "hi", "name": "Hindi", "native_name": "हिन्दी", "movie_count": 8}, … ] }
```

Imports are **CLI commands**, not HTTP endpoints (smaller attack surface):
`uv run catalog import-tmdb --languages te,en,hi --max 5000`.

```http
GET /v1/movies?q=baahu&language=te&limit=1
→ 200
{
  "items": [{
    "id": "4d2e…", "title": "Example Title", "original_title": "…",
    "release_date": "2015-07-10", "runtime_minutes": 159,
    "original_language": "te", "spoken_languages": ["te"],
    "genres": ["action", "drama"],
    "poster_url": "https://image.tmdb.org/t/p/w342/…",
    "popularity": {"value": 0.82, "source": "tmdb", "as_of": "2026-11-18T00:00:00Z"},
    "rating": {"mean": 7.6, "count": 4100, "source": "tmdb"}
  }],
  "next_cursor": "…"
}
```

**Changes in step 3.5a** (additive): every movie has `release_year` (set whenever the year
is known; `release_date` only when the exact day is). `popularity` gains `metric`:
`"sitelinks"` for Wikidata (= Wikipedia language editions with an article on the film) or
`"popularity"` for fixtures; different metrics are different kinds of number. Year filters
use `release_year`; `sort=release_date` places a year-only film at 1 January of its year.

**Search & browse as built (step 3.4)** — replaces the earlier "offset for relevance" plan:
- `q` (1–100 chars): a movie matches if **every typed word starts a word** of its title or
  original title (full text, prefix: `lant` finds Lantern), **or** the text **resembles** the
  title (pg_trgm word similarity ≥ 0.5: `lantrn` finds Lantern). Indic scripts work (vowel
  signs stay part of the word). Text with nothing searchable (`?!`) matches nothing.
- Filters: `genre` (our slugs), `language` (original language), `country` (released there),
  `year_from`/`year_to` (inclusive). Repeat a filter for OR (`language=te&language=hi`);
  different filters combine with AND. Unknown parameters → 422 (typo safety).
- `sort` (all best-first, ties by id): `relevance` (default with `q`; needs `q`) = 1 if every
  word matched + word similarity + whole-title similarity; `popularity` (default without
  `q`); `release_date` (newest first); `rating` (only ratings from ≥ 50 votes are ranked;
  the rest come last). Popularity and rating use the same source rule as the responses.
- Pagination is **keyset for every sort, including relevance**: `next_cursor` encodes the last
  item's sort value + id and a fingerprint of the query; reusing it with other filters or
  sort → 422. Inserts while paging can't cause repeats or gaps.
- Items are the same card shape as batch-get (`MovieSummary`); `limit` 1–100, default 20.
- Measured on 5,030 movies (dev laptop, in-process, 550 requests per run): p95 47–104 ms
  across 5 runs; page 50 costs the same as page 1 (see TASKS.md step 3.4).

```http
GET /v1/internal/movie-features?updated_since=2026-11-01T00:00:00Z&limit=1000
X-Service-Token: <redacted>
→ 200 { "items": [ {"movie_id": "…", "genres": [...], "original_language": "en",
          "spoken_languages": [...], "release_countries": ["IN","US"], "release_year": 2019,
          "popularity_raw": 54.3, "rating_mean": 7.1, "rating_count": 1300,
          "updated_at": "…"} ],
        "next_cursor": "…", "feature_version": 1 }
```

## 3. recommendation-service

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/v1/me/home` | 🔒 | Homepage rows (IDs + scores + reasons) |
| GET | `/v1/me/recommendations` | 🔒 | Single surface: `surface=top_picks`, `limit` |
| GET | `/v1/movies/{id}/similar` | public | Content-similar movies (non-personal) |
| POST | `/v1/me/events` | 🔒 | Batch of ≤50 interaction events |
| DELETE | `/v1/me/events` | 🔒 | Delete all events, feature state, rec logs |
| GET | `/v1/me/profile-debug` | 🔒 (dev only flag) | Learned affinities for learning/debugging |

```http
GET /v1/me/home
→ 200
{
  "request_id": "a1b2…", "algorithm_version": "hybrid-v1", "degraded": false,
  "rows": [
    { "id": "top_picks", "title": "Top picks for you",
      "items": [{ "movie_id": "…", "score": 0.71,
                  "reasons": [{"code": "language_pref", "text": "Because you chose Telugu"},
                              {"code": "genre_affinity", "text": "You often watch Thrillers"}] }] },
    { "id": "popular_lang_te", "title": "Popular Telugu films",
      "signal": {"type": "provider_proxy", "label": "Based on TMDB global popularity"},
      "items": [ … ] },
    { "id": "popular_country_IN", "title": "Popular releases in India",
      "signal": {"type": "provider_proxy", "label": "Released in India · ranked by global popularity"},
      "items": [ … ] }
  ]
}
```

```http
POST /v1/me/events
{
  "events": [
    { "event_id": "3f6c2b2e-…", "movie_id": "…", "event_type": "impression",
      "surface": "home:top_picks", "position": 3, "rec_request_id": "a1b2…",
      "occurred_at": "2026-11-20T10:05:00Z", "is_simulated": false },
    { "event_id": "8d1a…", "movie_id": "…", "event_type": "watch_progress", "value": 0.65,
      "surface": "details", "occurred_at": "…", "is_simulated": true }
  ]
}
→ 202 { "accepted": 2, "duplicates": 0 }
→ 403 problem+json if tracking consent is not granted
```

`watch_progress` **must** have `is_simulated: true` (we have no real playback) — server rejects otherwise.

## 4. Frontend BFF routes (Next.js, browser-facing)

| Route | Purpose |
|---|---|
| `POST /api/events` | Receives browser event batches, attaches token, forwards |
| ~~`PUT/DELETE /api/watchlist/[movieId]`~~ | Watchlist toggles: built as Server Actions instead (step 3.8a, `app/watchlist/actions.ts`) |
| `PUT /api/preferences` | Onboarding/settings submit |
| `DELETE /api/account` | Orchestrates cross-service deletion |

Pages fetch data in **server components** directly from services; route handlers exist
only for browser-initiated mutations.

## 5. Versioning & compatibility rules

- Adding optional fields / new endpoints: non-breaking, same `/v1`.
- Removing/renaming fields, changing types or semantics: new `/v2`, run both until the
  frontend migrates.
- Consumers must ignore unknown fields (tolerant reader).
