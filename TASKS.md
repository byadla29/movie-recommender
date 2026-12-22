# TASKS

Current phase: **Phase 3 — Catalog & UX (complete on branch `phase-3`; PR not opened yet)**
Next step: **owner pushes `phase-3` and opens the Phase 3 PR; after merge, plan Phase 4 (recommendations) as small steps.**

## Phase 0 — Design (done)
- [x] Inspect repository (only `CLAUDE.md` present; not yet a git repo)
- [x] `docs/requirements.md` — functional/non-functional requirements, journeys, MVP acceptance
- [x] `docs/architecture.md` — components, data ownership, failure modes
- [x] `docs/service-communication.md` — call map, timeouts/retries, sequences, broker gate
- [x] `docs/dataset-strategy.md` — MovieLens, TMDB, Wikidata, IMDb, fixtures; proxy labeling
- [x] `docs/database-design.md` — per-service schemas, isolation, deletion paths
- [x] `docs/api-contracts.md` — v1 endpoints and examples
- [x] `docs/frontend-design.md` — pages, components, tracking, a11y, tests
- [x] `docs/recommendation-design.md` — math, worked examples, evaluation, test list
- [x] `docs/implementation-plan.md` — structure, phases, timeline, decisions, risks
- [x] `docs/adr/0001-service-boundaries.md`
- [x] Owner approval of architecture + decisions D1–D8 (2026-11-18)

## Phase 1 — Foundation (done 2026-11-18)
- [x] `git init` (branch `main`), `.gitignore`, `.gitattributes` (LF), root README, `.env.example` files
- [x] Postgres init script: 3 databases + 3 roles, CONNECT revoked from PUBLIC
- [x] user-service skeleton (`/health`, `/ready`, JSON logs, request ID, problem+json, Alembic baseline)
- [x] catalog-service skeleton (same)
- [x] recommendation-service skeleton (same)
- [x] Next.js 16 skeleton (TS, Tailwind, ESLint, Vitest): landing page + `/status` BFF readiness page
- [x] `docker-compose.yml` with healthchecks; frontend degrades when a service is down
- [x] OpenAPI export script (`scripts/export-openapi.sh`, `--check` for CI) → `contracts/openapi/`
- [x] CI workflow (lint, type-check, unit + integration tests, contract drift, frontend, docker build)
- [x] First commit pushed to GitHub (`byadla29/movie-recommender`, `main`)

### Verified locally (2026-11-18)
| Check | Result |
|---|---|
| ruff check + format, mypy --strict (×3 services) | clean |
| pytest unit (×3) | 14 passed each |
| pytest integration vs Compose Postgres (×3) | 5 passed each (incl. role cannot connect to other DBs) |
| frontend lint, `tsc`, Vitest, `next build` | clean, 7 tests passed, build OK |
| `docker compose up --build` | 5/5 containers healthy; `/ready` = database ok, migrations ok |
| recommendation-service stopped | `/status` still 200, shows "Unreachable" |
| OpenAPI `--check` | no drift |

## Phase 2 — Identity & onboarding
Approved 2026-11-19 as 9 small steps, one commit each, on branch `phase-2`; merged to `main`
via one pull request at the end. Each step stops for owner review before committing.

Backend (no Clerk account needed):
- [x] 2.1 Vocabularies `contracts/vocab/{languages,genres,regions}.v1.json` + `scripts/check_vocab.py` + CI step
- [x] 2.2 user-service tables: users, preferences, languages, genres, consents (Alembic 0002)
- [x] 2.3 user-service token validation (JWT via JWKS; 401 on missing/expired/tampered)
- [x] 2.4 Preferences API `GET/PUT /v1/me/preferences` + ownership tests + contract update
- [x] 2.5 Consents API + `DELETE /v1/me`

Frontend (needs Clerk development keys in `frontend/.env.local`):
- [x] 2.6 Clerk sign-in/up/out + protected routes
- [x] 2.7 BFF client for user-service (forwards token, timeouts) + `/home` placeholder
- [x] 2.8 Onboarding form (region → languages → genres → consent; one page, four sections)
- [x] 2.9 Settings page (edit, consent, delete account) + Phase 2 docs and acceptance checks

### Phase 2 acceptance (implementation-plan.md)
| Criterion | Evidence |
|---|---|
| Unauthenticated API calls → 401 | user-service unit tests (every `/v1/me` endpoint); live: no token → 401 |
| Tampered/expired token → 401 | `test_auth.py`: 12 bad-token kinds; live: forged token → 401 |
| User A cannot read user B's data | integration tests: Alice/Bob isolation (preferences, consents, deletion) |
| Onboarding persists and redirects to `/home` | owner end-to-end test (step 2.8) + DB check |
| Account deletion removes user-service data (+ identity) | owner end-to-end test (step 2.9): 0 rows in all 5 tables, `DELETE /v1/me` 204, Clerk user deleted |

### Verified (Phase 2)
| Step | Check | Result |
|---|---|---|
| 2.1 | `python scripts/check_vocab.py` | OK, 3 files valid (exit 0) |
| 2.1 | checker on deliberately broken copies (duplicate, unsorted, bad slug, region under wrong country) | 4 errors reported (exit 1) |
| 2.1 | ruff check/format + `mypy --strict` on `scripts/check_vocab.py` | clean |
| 2.2 | user-service ruff check/format, mypy (src, strict) | clean |
| 2.2 | user-service unit tests | 18 passed (4 new model tests) |
| 2.2 | user-service integration tests vs Compose Postgres | 18 passed: models = migrations, downgrade/upgrade round trip, cascade delete, 7 invalid rows rejected, unique rank, unique `user_sub` (all in rolled-back transactions) |
| 2.2 | old container vs migrated DB → rebuilt container | `/ready` 503 "at 0002, expected 0001" → 200 ready |
| 2.2 | OpenAPI `--check` | no drift (no API change in this step) |
| 2.3 | user-service ruff check/format, mypy (src, strict) | clean |
| 2.3 | user-service unit tests | 55 passed (37 new auth tests: 12 bad-token kinds × verifier + HTTP, audience/azp, 503 cases, local JWKS server, no token in logs) |
| 2.3 | each bad token rejected for the intended reason (printed) | DecodeError, InvalidSignature ×2, InvalidAlgorithm ×2, Expired, Immature, InvalidIssuer, MissingClaim ×2, empty sub, oversized |
| 2.3 | OpenAPI `--check` | no drift (no route uses auth yet; first in 2.4) |
| 2.3 | `docker compose up -d --build --wait` | 5/5 healthy; user-service `/ready` ok; image has pyjwt 2.15.1, cryptography 50.0.2 |
| 2.4 | user-service ruff check/format, mypy (src, strict) | clean |
| 2.4 | user-service unit tests | 78 passed (23 new: domain rules, 401s, 422 shape + vocabulary errors) |
| 2.4 | user-service integration tests vs Compose Postgres | 26 passed (8 new: 404 before onboarding, PUT→GET, idempotent, replace incl. rank swap, rejected PUT changes nothing, crash mid-save rolls back, **Alice/Bob isolation**, user row from token sub) |
| 2.4 | row counts in local `user_db` after tests | 0 users / 0 preferences / 0 languages (rollback fixture works) |
| 2.4 | `scripts/sync-vocab.sh --check`, OpenAPI `--check` | no drift; contract now lists `/v1/me/preferences` with HTTPBearer, 401/404/422/503 |
| 2.4 | rebuilt container | `/ready` ok; vocab in image (22 languages); `/v1/me/preferences` → 503 "Authentication is not configured" (fail closed until 2.6) |
| 2.5 | user-service ruff check/format, mypy (src, strict) | clean |
| 2.5 | user-service unit tests | 92 passed (14 new: consent default, DB purposes = domain purposes, 401 ×3, unknown purpose, strict boolean ×4, extra fields, OpenAPI refs resolve, every `/v1/me` endpoint needs a bearer token) |
| 2.5 | user-service integration tests vs Compose Postgres | 33 passed (7 new: default off + GET creates nothing, grant→withdraw, idempotent, per-user, delete removes all of Alice's rows and none of Bob's, delete twice, delete unknown user); 0 rows left |
| 2.5 | OpenAPI contract | regenerated, no drift; shared `Problem` schema shrank file 1429 → 666 lines |
| 2.5 | rebuilt container | `/ready` ok; consents/DELETE → 503 until auth configured |
| 2.6 | frontend lint, typecheck | clean |
| 2.6 | `npm test` (Vitest) | 13 passed (6 new: proxy skips Clerk only for `/api/health`) |
| 2.6 | `next build` with real keys and with keys blanked (CI case) | both succeed; `/`, `/home`, `/sign-in`, `/sign-up`, `/status` are Partial Prerender |
| 2.6 | first Docker run without keys | **found bug**: every page 500 incl. health → container unhealthy; fixed (health skips Clerk; keys wired) |
| 2.6 | rebuilt frontend container | healthy; `/`, `/status`, `/sign-in`, `/sign-up`, `/home` 200; signed-out `/home` → `/sign-in?redirect_url=…/home` |
| 2.6 | real secret in image files | 0 files (only Clerk's own `startsWith("sk_test_")` code matches the prefix) |
| 2.7 | Clerk issuer derived from publishable key (base64 of `<host>$`) | confirmed: JWKS at `<issuer>/.well-known/jwks.json` serves 1 RSA key, `alg=RS256` |
| 2.7 | user-service with `AUTH_ISSUER` + `azp` allow-list | no token → 401, forged token → 401 (was 503 before configuring) |
| 2.7 | frontend lint, typecheck, `next build` (keys blanked) | clean |
| 2.7 | `npm test` (Vitest) | 36 passed (23 new: client headers/timeout/status mapping/bounded retry/no token in results; summary states) |
| 2.7 | **end to end** (owner signed in, opened `/home`) | page: "You haven't chosen…"; user-service logs: `GET /v1/me/preferences` → 404, no 401 → real Clerk token accepted (iss, azp, RS256, exp); 0 rows created; 0 tokens in logs |
| 2.8 | frontend lint, typecheck, `next build` (keys blanked), `sync-vocab.sh --check` | clean; `/onboarding` is Partial Prerender |
| 2.8 | `npm test` (Vitest) | 63 passed (27 new: vocab labels, form parsing/checks/server-error mapping/prefill, Server Action decisions incl. consent failure, form a11y labels, tracking off by default, errors keep choices) |
| 2.8 | **end to end, flow A** (owner): `/home` → redirected to `/onboarding` → saved → `/home` shows names | user-service: GET prefs 404 ×2, GET consents 200, PUT prefs 200, PUT consent 200, GET prefs 200; DB: 1 user, codes only (country, 2 ranked languages, 5 genres, consent); 0 tokens in logs |
| 2.8 | flow B (edit + error + re-save) | owner reported OK; logs show no second save, so the edit/re-save path is covered by automated tests only |
| 2.9 | frontend lint, typecheck, `next build` (keys blanked) | clean; `/settings`, `/goodbye` built |
| 2.9 | `npm test` (Vitest) | 83 passed (20 new: tracking action strict values, delete order user-service→Clerk, no deletion without exact "DELETE", failure messages, sign-out after deletion, Next.js internal errors rethrown) |
| 2.9 | all 3 Python services: ruff, format, mypy, unit, integration | clean; user 92+33, catalog 14+5, reco 14+5 passed; OpenAPI no drift; vocab valid + copies in sync |
| 2.9 | **account deletion end to end** (owner) | `DELETE /v1/me` 204 (`had_data: true`); users/preferences/languages/genres/consents all 0; Clerk user deleted; 0 tokens in logs |
| 2.9 | **found bug** in that run | 13 false "unavailable" warnings + `crypto.randomUUID()` prerender errors: background prerender (link prefetch) aborts were caught as outages. Fixed with `connection()` before service calls and `unstable_rethrow` in catch blocks; after fix, 7 real page loads → 0 warnings, 0 errors |
| 2.9 | privacy toggle (Turn on/off) | **not exercised manually** (no consent PUT in logs); covered by automated tests only |

## Phase 3 — Catalog & UX
Approved 2026-11-20 as 9 steps, one commit each, on branch `phase-3` (from `main` after PR #2
merged). Decisions: MovieLens import **deferred to Phase 4** (used for evaluation there);
initial TMDB catalog target **~5,000 titles** (te, hi, ta, en).

- [x] 3.1 catalog-service schema (Alembic 0002) + pg_trgm
- [x] 3.2 Fictional fixture movies + idempotent import command (`import_runs`, licence note)
- [x] 3.3 Read API: movie details, batch-get, genres, languages
- [x] 3.4 Search & browse (full-text + trigram, filters, sort, pagination); p95 measured on 5k+ movies
- [x] 3.5a Catalog ready for real data: `release_year`, `wikidata` source, popularity `metric`, check-constraint names repaired (migration 0003), ADR 0002 (Wikidata instead of TMDB)
- [x] 3.5-fix user-service: repair its 8 doubled check-constraint names (same 0002 bug) + guard test (migration 0003)
- [x] 3.5b Wikidata import command (contact in User-Agent, batched, polite retries, genre mapping, CC0 licence note); local catalog = 4,871 real films
- [x] 3.6 Watchlist in user-service (validates movie via catalog: first service-to-service call)
- [x] 3.7 Frontend: search page + movie details page
- [x] 3.8a Frontend: watchlist button (movie page) + `/watchlist` page via Server Actions
- [x] 3.8b Frontend: popular rows (labelled), data-source credits (Wikidata), `/about/data`
- [x] 3.9 Phase 3 acceptance checks + docs (README, architecture, implementation plan now say Wikidata)

### Verified (Phase 3)
| Step | Check | Result |
|---|---|---|
| 3.1 | catalog-service ruff check/format, mypy (src, strict) | clean |
| 3.1 | catalog-service unit tests | 20 passed (6 new: tables, cascades, genre RESTRICT, no FKs outside the service, generated search column, indexes) |
| 3.1 | catalog-service integration tests vs Compose Postgres | 28 passed (23 new: models = migration incl. computed tsvector + trigram GIN, downgrade/upgrade, pg_trgm enabled by `catalog_svc`, search words from both titles, cascade delete, genre in use can't be deleted, external-id uniqueness ×2, 14 invalid rows rejected, finished import accepted) |
| 3.1 | old container vs migrated DB → rebuilt container | `/ready` 503 "at 0002, expected 0001" → 200 ready; 8 tables owned by `catalog_svc`; 0 movies |
| 3.2 | catalog-service ruff check/format, mypy (src, strict); `sync-vocab.sh --check` | clean; catalog-service now has its own vocab copies |
| 3.2 | catalog-service unit tests | 46 passed (26 new: bundled file valid, 8/8/7/7 languages, every genre used, record fields, 7 meaning problems, 9 shape problems with locations incl. NaN/Infinity and typo'd keys, all problems reported together, licence note required, CLI: invalid file never touches the DB, missing file, bad usage exit 2) |
| 3.2 | catalog-service integration tests vs Compose Postgres | 33 passed (5 new: first import inserts 30 + run row, all details stored, **second import 0 inserted / 30 skipped, same ids**, changed movie updated in place, failed import writes nothing + run marked `failed`) |
| 3.2 | **found problem** while testing | integration tests hung: on this Windows machine `localhost` now tries IPv6 first (≈2 s stall, then IPv4) and Alembic's connection had **no timeout**, so it waited forever. Fixed: Alembic uses the app's 2 s connect timeout; local examples use `127.0.0.1` (0.18 s) |
| 3.2 | rebuilt container: `catalog import-fixtures` ×2 | run 1: 30 inserted; run 2: 0 inserted, 30 up to date; DB: 30 movies, 30 external ids, 18 genres, 63 movie-genre links, 60 metrics, 2 `succeeded` import runs with licence note; te 8 / hi 8 / ta 7 / en 7 |
| 3.3 | catalog-service ruff check/format, mypy (src, strict); OpenAPI export `--check` | clean; contract regenerated (+4 endpoints, shared `Problem` schema) |
| 3.3 | catalog-service unit tests | 66 passed (20 new: source preference tmdb > fixture, MovieLens never shown, rating mean+count from one source, 0 votes → no rating, poster URLs; API with fake repository: full details shape, nulls/empty lists, 404/422 problem+json, batch order/missing/duplicates, 5 bad batch bodies, genres, language names; every `$ref` resolves, all reads public) |
| 3.3 | catalog-service integration tests vs Compose Postgres | 38 passed (5 new on the 30 fixtures: details, **batch-get = 6 SELECTs for 1 and for 30 movies**, adult titles invisible everywhere, genre counts (drama 12), languages hi 8/te 8/en 7/ta 7) |
| 3.3 | **found problem** in older tests | 3.1 schema tests used fixed ids (`fixture/fx-001`, TMDB `12345`/`1`/`2`) that clash with real imported data → random `test-…` ids; tests no longer assume an empty database |
| 3.3 | fixtures gained a made-up `vote_average`; rebuilt container, `catalog import-fixtures` | `0 inserted, 30 updated` (update path exercised for real) |
| 3.3 | real HTTP on :8002 | details 200 with fixture-labelled popularity/rating, `poster_url` null; batch `[fx-001, unknown, fx-001]` → 1 item + 1 missing; unknown id 404 problem+json; `abc` 422; genres with counts; languages with correct native names (UTF-8 verified byte-wise) |
| 3.4 | catalog-service ruff check/format, mypy (strict); OpenAPI export `--check` | clean; contract regenerated (+`GET /v1/movies`) |
| 3.4 | catalog-service unit tests | 106 passed (40 new: prefix tsquery incl. injection chars and Telugu/Hindi/Tamil words, cursor round trip for float/date/NULL keys, cursor from another search, 4 malformed cursors; API: next page via limit+1, cursor passed back, filters normalised, 13 bad requests → 422 before any DB call, cursor reuse with other filters) |
| 3.4 | catalog-service integration tests vs Compose Postgres | 59 passed (21 new on the 30 fixtures: typo/prefix/case/original-title search, unrelated text finds nothing, AND/OR filters, country = released in, inclusive years, all 3 sorts page through all 30 with no repeats and never-increasing keys, relevance paging = single page, few-votes ratings sorted last, **insert during paging causes no repeat**, adult hidden, Telugu-script search ×3) |
| 3.4 | **found bug**: Indic search | Python regex `\w` treats vowel signs as non-letters, so "తెలుగు" split into "త","ల","గ" (Postgres keeps one word). Fixed: words = letters + combining marks + digits |
| 3.4 | **found problem**: deep pages slower | EXPLAIN on 5k movies: Postgres inlined the popularity subquery into ORDER BY and the keyset condition (up to 4× per movie) and the higher estimate triggered JIT (21 of 44 ms). Fixed: `MATERIALIZED` CTE + `jit=off` for this service's connections. Page 1 / 10 / 50 medians: before 39 / 74 / 58 ms → after 46 / 48 / 48 ms |
| 3.4 | **p95 on 5,030 movies** (5,000 synthetic, rolled back; 11 scenarios × 50 requests, in-process, dev laptop) | runs: 47, 68 ms (before Docker restart); 104, 89, 66 ms (after restart, same code). Target p95 < 100 ms (our working budget inside the BFF's 800 ms timeout): met in 4 of 5 runs; laptop noise is large. **Re-measured in 3.9 on the 4,871 real Wikidata films: p95 76.8 and 75.7 ms (2 runs × 600 requests)** |
| 3.4 | query plans | typo search: Postgres chose a full scan (11.6 ms); forced index route (BitmapOr of `ix_movies_search_tsv` + `ix_movies_title_trgm`) 5.8 ms — both fine at 5k; indexes confirmed usable |
| 3.4 | rebuilt container, real HTTP on :8002 | typo `lantrn` → The Lantern Keeper; te by rating 7.8/7.4/7.2; ta + horror/mystery → The Coral Detective; `genres=` → 422; page 2 via cursor; cursor reused with other filter → 422 |
| 3.5a | **decision**: TMDB terms read in full (2023-10-20 version) | §1.C forbids use "in connection with … a machine learning (ML) or artificial intelligence (AI) based Application"; ML training = commercial use; 6-month cache limit → owner chose **Wikidata (CC0)**; ADR 0002 |
| 3.5a | Wikidata exploration (read-only, contact in User-Agent; without it: HTTP 403 ×8) | films: te 7,299 / hi 8,157 / ta 6,667 / en 73,216; top-50 te: all have en+te labels, description, country, IMDb id; 33 runtime; **25 year-only dates**; en titles often only `mul`; release countries rare (5/50 list IN); one all-in-one query timed out (60 s) → batches of 50 take 3–20 s |
| 3.5a | **found bug** (from 3.1): all 21 catalog CHECK constraints named `ck_<t>_ck_<t>_…` (one truncated at 63 chars); same in user-service (8 of 8) | naming convention prefixed 0002's full names again; compare_metadata ignores CHECKs. Fixed for catalog in 0003 (explicit renames, `op.f()`) + guard test comparing DB names with models; user-service = step 3.5-fix |
| 3.5a | **found bug** in my first 0003: `release_date IS NULL OR release_year = EXTRACT(…)` let a date with NULL year through (`NULL = 2015` is unknown, and CHECK only rejects false) | caught by its test; fixed with `release_year IS NOT NULL AND …`; local catalog DB re-applied (`downgrade 0002` → `upgrade head`) with owner's OK: 30 movies + 3 runs kept, 30 years filled, 0/23 doubled names |
| 3.5a | catalog-service ruff, format, mypy; OpenAPI `--check` | clean; contract +`release_year`, +`popularity.metric` |
| 3.5a | catalog-service unit tests | 112 passed (6 new: sitelinks labelled, wrong-named wikidata metric ignored, wikidata over fixture, year-only movie JSON, exact date decides year, year kept without inventing a date) |
| 3.5a | catalog-service integration tests | 67 passed (8 new: 0003 back-fills year, 3 year rules, year-only allowed, wikidata source allowed ×3 tables, DB check names = models, year-only film filtered + sorted by its year) |
| 3.5a | rebuilt container; `catalog import-fixtures`; HTTP | `0 inserted, 0 updated, 30 already up to date` (back-fill = importer's values); responses show `release_year` + `popularity.metric` |
| 3.5-fix | user-service migration 0003 (renames only) rehearsed in a rolled-back transaction | 0002: 8/8 doubled → upgrade 0/8 → downgrade 8/8 → re-upgrade 0/8; real DB still at 0002 afterwards; 1 user untouched |
| 3.5-fix | user-service ruff, format, mypy; unit; integration | clean; 92 passed; 34 passed (1 new: DB CHECK names = models) |
| 3.5-fix | real user_db after tests; rebuilt user-service container | version 0003, 0 doubled names, 1 user kept; `/ready` → ready (database ok, migrations ok); OpenAPI no drift |
| 3.5b | **decision** (owner): delete the 30 fictional fixture movies from the local catalog before the real import | one transaction: 30 movies + their rows deleted, 5 import runs kept as history; fixture file + `import-fixtures` kept for tests/demos |
| 3.5b | dry runs (`--dry-run`, nothing written) | 20/lang: 76 usable films, 183 s; 50/lang: 190 usable, 1 adult skipped, 131 s; in Docker 10/lang: 37 usable, service env holds no contact |
| 3.5b | **full import #1** (1,250 per language) | 4,870 inserted in 363 s, 107 requests, DB write 38 s; 27 adult skipped; 103 found under two languages (kept once); 1 duplicate IMDb id dropped |
| 3.5b | DB after import #1 | te 1,249 / en 1,234 / hi 1,224 / ta 1,163; year known te 98% hi 100% ta 93% en 100%; IMDb links 4,822; 86% have a genre |
| 3.5b | **found problem**: ~380 native titles carried Wikipedia notes ("शूल (1999 फ़िल्म)") | `clean_label` strips a trailing "(…)" only if it contains a film word (9 tests); after import #2: 0 titles with such notes |
| 3.5b | **found bug**: import #2 → `1 inserted, 4870 updated, 0 already up to date` | writer compared metric `(value, as_of)`; Wikidata runs are stamped "now", so every film looked changed (fixtures use a fixed date, so tests missed it). Fixed: compare values only; unchanged value keeps its first `as_of`. 2 regression tests |
| 3.5b | **found problem** in migration tests | with Wikidata rows present, downgrading below 0003 rightly fails (old CHECK lacks `wikidata`); the 2 tests now empty the catalog inside their rolled-back transaction |
| 3.5b | **import #3** (after the fix) | `0 inserted, 0 updated, 4871 already up to date`: idempotent on live data |
| 3.5b | search/browse on 4,871 real films (real HTTP :8002, median of 5 warm, worst) | baahubali 19/27 ms, typo bahubali 20/31, Telugu బాహుబలి 18, Hindi दंगल 18, `the` 42/63, te popular 30/57 (Baahubali, RRR, Baahubali 2), ta thriller 2015+ 22/24 (24, I, Master), newest 21/24 (2026 films) |
| 3.5b | catalog-service ruff, format, mypy | clean |
| 3.5b | catalog-service unit tests | 164 passed (52 new: mapping incl. titles/dates/runtime units/genres/adult/labels, SPARQL client: User-Agent, 1 s spacing, Retry-After, backoff, no retry on 4xx/500, contact never in errors; query injection rejected; fetch with fake Wikidata; CLI: no contact → no network, bad args) |
| 3.5b | catalog-service integration tests | 72 passed (5 new: import twice + IMDb links, corrected IMDb id replaces link, API labels sitelinks, later run with same data changes nothing, unchanged metric keeps its date) |
| 3.6 | migration 0004 (`watchlist_items`) rehearsed in a rolled-back transaction | 0003 → 0004 (table + index) → 0003 → 0004; real DB still at 0003 with its 1 user afterwards; then applied for real by the integration fixture (additive, empty table) |
| 3.6 | user-service ruff, format, mypy; OpenAPI export `--check` | clean; contract +4 watchlist endpoints |
| 3.6 | user-service unit tests | 134 passed (42 new: catalog client with fake network: 200/404, one retry after timeout/refused/500/502/503, gives up after 2, other 4xx not retried, unset URL fails closed, request ID forwarded, 0.5 s timeout, **hanging call stops at the deadline, even with all 4 workers stuck**; cursor round trip + 7 malformed; id lists: order, duplicates, 100 ok / 101 rejected; 401 ×4; 422 ×7 before any DB call) |
| 3.6 | user-service integration tests (real Postgres, fake catalog) | 45 passed (11 new: add 201 then 200 with one catalog call; unknown 404 leaves no user row; catalog down → 503 + Retry-After, nothing saved; catalog down still allows list/remove/re-add; full list 409 without catalog call; newest first, 3 pages of 2+2+1 with timestamp ties, no repeats; reading creates no user; contains in asked order; remove idempotent; bob can't see/change alice's list; account deletion removes watchlist) |
| 3.6 | real Docker: user-service's catalog client inside its container | real Baahubali id → exists (42–65 ms incl. new connection), made-up id → not found (6–9 ms); no token → 401 |
| 3.6 | **found problem** in the outage test (catalog container stopped) | one check took **10.3 s**, not ~1 s: Docker DNS needs 3–7 s to say "no such name" (measured) and httpx's timeout starts after name lookup. Fixed: 1.5 s deadline for the whole check on a 4-worker pool. Re-test: **1.5 s** → 503; `/ready` stays ready; catalog back → works again with no restart |
| 3.6 | **found design conflict** (Phase 0 docs) | BFF waited 800 ms for watchlist PUT, but user-service may need up to 1.5 s to confirm with catalog → BFF PUT timeout set to 2,500 ms in service-communication.md (BFF built in 3.8) |
| 3.7 | refactor: shared `lib/api/http.ts` (timeout, retries, typed results) used by user-service and catalog clients | existing 26 API-client tests pass unchanged (behaviour kept) |
| 3.7 | frontend lint, typecheck (`next typegen && tsc`) | clean |
| 3.7 | frontend tests (Vitest, run from `C:\`) | 122 passed in 16 files (new: catalog client ×6, search URL rules ×15, formatting ×9, cards/grid ×6, placeholder colours ×3 = 39 new) |
| 3.7 | production build in the rebuilt frontend container | compiled; `/search` and `/movies/[id]` partially prerendered (static shell + streamed signed-in part); container healthy |
| 3.7 | signed-out visits to `/search?q=baahubali`, a real movie, a malformed id | HTTP 200 with streamed sign-in redirect (known Clerk + Cache Components behaviour); **no film data in the page** |
| 3.7 | frontend container → catalog (the URL the pages use) | baahubali → both films 178 ms (first connection); te + thriller + 2015+ → Saaho, Pushpa 1 & 2 in 95 ms; languages 9 ms |
| 3.7 | owner's browser check (signed in) | owner approved the commit; no separate browser result reported |
| 3.8a | frontend lint, typecheck | clean |
| 3.8a | frontend tests (Vitest, run from `C:\`) | 153 passed in 19 files (31 new: watchlist client ×5 incl. PUT 2.5 s + no retry, DELETE one retry; batch-get ×2; join/messages/cursor/id rules ×9; Server Actions ×13 incl. tampered forms call nothing, failures never claim "saved", signed-out error not swallowed, remove refreshes only on success; button ×2) |
| 3.8a | production build in the rebuilt frontend container | compiled; `/watchlist` partially prerendered; all 5 containers healthy |
| 3.8a | signed-out `/watchlist` (with and without cursor) | HTTP 200 with streamed sign-in redirect; no watchlist content |
| 3.8a | frontend container → catalog batch-get / user-service | real Baahubali id found + made-up id in `missing` (114 ms); user-service watchlist without token → 401 |
| 3.8a | owner's browser check (signed in: add, list, remove) | owner approved the commit; no separate browser result reported |
| 3.8b | frontend lint, typecheck | clean |
| 3.8b | frontend tests (Vitest, run from `C:\`) | 161 passed in 22 files (8 new: home rows ×5 incl. your language order, cap of 3, never claims regional popularity, all-films only without preferences; row section/list/"See all" name ×1; footer credit ×1; `/about/data` sections ×1) |
| 3.8b | production build in the rebuilt frontend container | compiled; `/home`, `/about/data` partially prerendered; container healthy |
| 3.8b | signed-out `/about/data` and `/` | 200; page content and the footer credit (Wikidata, CC0, About the data) present without signing in |
| 3.8b | frontend container → catalog, the exact Home row queries | te: Baahubali (48), RRR (45), Baahubali 2 (36) in 212 ms (first connection); en / all: Titanic (139), Forrest Gump (138), The Godfather (133) in 30–36 ms; kn: 0 films ("no films in this language yet") in 9 ms |
| 3.8b | owner's browser check (signed in: Home rows, footer, About the data) | owner approved the commit; no separate browser result reported |
| 3.9 | **re-imports make no duplicates** (catalog DB) | 4,871 movies = 4,871 distinct Wikidata ids; 0 films without one; 4,823 distinct IMDb ids; metrics 4,871 = distinct (movie, source, metric). Only same title+year+language pair: "Gnana Soundari" 1948 ta = **two real rival films** (Q27116189, Q20649336; different directors). Import history: 4,870 inserted → (as_of bug, fixed in 3.5b) → `0 inserted, 0 updated, 4871 up to date` |
| 3.9 | **licences recorded** in `import_runs` | every run (3 Wikidata, 5 fixture) has a licence note; 0 missing; Wikidata runs: "CC0 1.0 public domain dedication" |
| 3.9 | **search p95 on real data**: `search_benchmark.py --real` (new flag: 0 synthetic films, 12 real-title scenarios incl. Telugu/Hindi script, typo, prefix, no match), 4,871 films, 12 × 50 requests, in-process, dev laptop | run 1: **p50 44.2 / p95 76.8 ms**; run 2: **p50 51.1 / p95 75.7 ms**; worst scenario p95 82.4 ms (prefix `pus`); target p95 < 100 ms met in both runs. Deep pages (most popular) p95: page 1 89.4 / 89.0, page 10 103.7 / 92.5, page 50 60.0 / 47.8 ms (one page-10 run just over budget: laptop noise, see 3.4) |
| 3.9 | **pagination on real data**: walked every page with real cursors (limit 100, real HTTP :8002) | `language=te`: 13 pages, 1,249 films, 0 repeats, 0 missing (1.7 s); all films: 49 pages, 4,871, 0 repeats (3.6 s); te by release date: 13 pages, 1,249, 0 repeats. Plus the 3.4 tests (all sorts, insert during paging) |
| 3.9 | frontend container → catalog (the network path pages use), 20 requests each | te popular row p50 16.6 ms; `bahubali` 10.7 ms; all-films row 23.0 ms; `pus` 18.6 ms; worst 97.6 ms (all well inside the 800 ms BFF timeout) |
| 3.9 | **attribution visible** signed out | `/`, `/about/data`, `/search`, `/search?q=baahubali`, a movie URL: all 200 with Wikidata + CC0 in the footer |
| 3.9 | **outage test**: catalog container stopped, then started | user-service's real catalog client: 1.504 / 1.503 / 1.502 s → `CatalogUnavailable` (1.5 s deadline holds); frontend fetch to catalog gave up at 805 ms (800 ms budget); frontend `/api/health` 200 and user-service `/health` 200 throughout; catalog back healthy in ~10 s, no other restarts |
| 3.9 | full CI-equivalent run | user-service: ruff/format/mypy clean, unit 134, integration 45 passed; catalog-service: clean, unit 164, integration 72; recommendation-service: clean, unit 14, integration 5; OpenAPI `--check`, `check_vocab.py`, `sync-vocab.sh --check` OK; frontend lint + typecheck clean, Vitest 161 passed in 22 files, `npm run build` OK; catalog still 4,871 films after the integration tests; all 5 containers healthy |
| 3.9 | owner's signed-in browser check (search → movie → add to watchlist → `/watchlist` → remove; Home rows) | see checklist in the 3.9 summary; result to be reported by owner |

### Phase 3 acceptance (implementation-plan.md)
| Criterion | Evidence |
|---|---|
| Re-running imports creates no duplicates | 3.2 + 3.5b tests (import twice → 0 new); real catalog: 3rd Wikidata import `0 inserted, 0 updated`; 3.9 DB check: 0 duplicate source ids |
| Search p95 measured on 5k+ movies | 3.4: 5,030 movies (synthetic), p95 47–104 ms; 3.9: 4,871 real films, p95 76.8 / 75.7 ms. (Real catalog is 4,871, just under 5k: the synthetic 5k run covers the size) |
| Pagination tested | 3.4 integration tests (3 sorts, no repeats, insert during paging); 3.9 every-page walk on real data, 0 repeats / 0 missing |
| Attribution visible | footer credit on every page + `/about/data`, checked signed out (3.8b, 3.9) |
| Licences recorded in `import_runs` | licence note required by the importer (3.2 tests); 3.9: 8/8 runs have one |

## Phase 4 — Recommendations
- [ ] Feature sync + popularity jobs
- [ ] Preference matching, content similarity, hybrid ranking, MMR, language floor, explanations
- [ ] `/v1/me/home`, `/v1/movies/{id}/similar`, request logging
- [ ] Homepage rows with reasons + proxy badges; BFF fallback
- [ ] Offline evaluation CLI (MovieLens)

## Phase 5 — Interactions
- [ ] Consent-gated idempotent events endpoint + affinity updates
- [ ] Fatigue, skip suppression, exploration slots
- [ ] Frontend tracking + like/skip/simulated watch
- [ ] Simulation harness; Andhra scenario acceptance test

## Phase 6 — Quality & deployment
- [ ] Contract, E2E, a11y tests; load-test baseline; deployment; runbooks

## Phase 7 — Advanced (each gated by an ADR)
- [ ] MF/ALS, learned ranker, async pipeline, caching, vector retrieval

## Decisions log
| ID | Decision | Status |
|---|---|---|
| ADR-0001 | Three services + BFF, DB-per-service | Accepted 2026-11-18 |
| D1–D8 | See `docs/implementation-plan.md` §3 (recommended option in each row) | Approved 2026-11-18 |
| P1-a | Sync SQLAlchemy + psycopg 3 (threadpool endpoints) instead of async | Phase 1 |
| P1-b | Migrations run on container start in local Compose only (`RUN_MIGRATIONS_ON_START`) | Phase 1 |
| P1-c | Use `127.0.0.1`, not `localhost`, for published ports (Windows IPv6 hang) | Phase 1 |
| P2-a | Vocabularies are contract files validated locally by each service (not fetched from another service at runtime) | Approved 2026-11-19 |
| P2-b | DB CHECKs validate code format; vocabulary membership is checked in application code. No `display_name`/`deleted_at` columns (data minimisation; hard delete + cascade) | Step 2.2 |
| P2-c | Integration tests run inside rolled-back transactions so they never change local data | Step 2.2 |
| P2-d | PyJWT (+cryptography) verifies tokens locally via JWKS; RS256 only; 401 generic message; JWKS unreachable or auth unconfigured → 503 (fail closed) | Step 2.3 |
| P2-e | Services get vocab as build-time copies (`scripts/sync-vocab.sh`, CI `--check`), because each Docker build only sees its own folder | Step 2.4 |
| P2-f | Layering `api` (HTTP/Pydantic) → `domain` (pure rules) → `repositories` (SQL); write routes commit explicitly before responding | Step 2.4 |
| P2-g | Consent: no row = not granted; strict booleans; latest answer only (no history yet). Deletion: per-service idempotent `DELETE /v1/me`, BFF orchestrates, identity deleted last | Step 2.5 |
| P2-h | Clerk `@clerk/nextjs` 7.x; `proxy.ts` runs `clerkMiddleware()` (no route rules there; `createRouteMatcher` is deprecated); pages gate with `auth.protect()` inside `<Suspense>`; `/api/health` bypasses Clerk | Step 2.6 |
| P2-i | Publishable key = Docker build arg (public, baked into JS); secret key = runtime-only `env_file` from `frontend/.env.local` | Step 2.6 |
| P2-j | BFF→user-service: pure client (token + URL as inputs) + `server-only` wrapper getting the Clerk token; typed results; 1500 ms timeout; 1 retry for reads on "unavailable" only | Step 2.7 |
| P2-l | One `/settings` page (preferences summary + Edit, consent toggle, delete account); deletion = user-service then Clerk `deleteUser`, then browser `signOut` → `/goodbye`; typed "DELETE" checked on server; service calls wait for `connection()` and never swallow Next.js internal errors | Step 2.9 |
| P2-k | Onboarding = one page, four fieldsets, real `<form>` + Server Action (works without JS); 5 ordered language slots; quick checks in the BFF, user-service authoritative; preferences then consent as two idempotent PUTs; idempotent PUTs retried once; `/home` redirects to `/onboarding` on 404; frontend gets vocab copies via `sync-vocab.sh` | Step 2.8 |
| P3-a | Watchlist add confirms the movie with catalog (`GET /v1/movies/{id}`): 0.5 s per attempt, 1 retry (timeout/network/5xx), **1.5 s hard deadline**, 4 concurrent checks max; already-saved movies skip the call; no catalog → 503, never store unconfirmed ids; `/ready` independent of catalog; 1,000 items per user (row lock); allowed before onboarding | Step 3.6 |
| P3-b | Movie data from Wikidata (CC0), not TMDB (terms forbid ML use); popularity = Wikipedia-article count, always labelled as a proxy; MovieLens deferred to Phase 4 (evaluation only) | ADR 0002, steps 3.5a–3.5b |
| P3-c | BFF writes via Server Actions (`useActionState`), not BFF API routes; watchlist page = one user-service page + one catalog batch-get | Step 3.8a |

## Blockers / needs from owner
- None. (TMDB is not used: ADR 0002. `WIKIDATA_CONTACT` is set in the owner's local `.env`.)

## Known issues / risks
- Vitest fails on Windows when the shell cwd has a lowercase drive letter (`c:\`); run from `C:\` (see README).
- Signed-out request to a protected page returns HTTP 200 with a streamed redirect (Clerk +
  Cache Components trade-off); no protected content is rendered. Data is protected by the
  services' token checks regardless.
- Starlette warns that `httpx` in TestClient is deprecated in favour of `httpx2`; harmless for now.
- 14 "high" npm audit findings are in dev-only dependencies; production deps report 0.
- GitHub Action versions in CI are pinned to major tags, not commit SHAs (tighten in Phase 6).
- Search speed is measured on a dev laptop in-process (p95 ~76 ms on 4,871 films; occasional single runs >100 ms). Not a capacity claim; a real load test is Phase 6.
- Catalog holds 4,871 films (te/hi/ta/en, top by Wikipedia-article count). No posters (Wikidata has no licensed artwork): colour placeholders. Wikipedia-article count reflects fame across Wikipedias, not regional watching.
- Owner's signed-in browser checks for 3.7–3.9 were not separately reported.
- mypy checks only `src/`; tests and migrations are not type-checked (would need a `py.typed`
  marker and config change). Candidate small improvement.
