# catalog-service

Owns movie metadata, genres, languages, countries, provider metrics, search and
import jobs (see `docs/architecture.md`). Phase 3 so far: catalog schema and the fixture
import command, the read API, and search & browse.

| Endpoint | Purpose |
|---|---|
| `GET /health` | Liveness: process is up (no dependencies checked) |
| `GET /ready` | Readiness: database reachable and migrations at head |
| `GET /docs` | Swagger UI (local only) |
| `GET /v1/movies` | Search & browse: typo-tolerant `q`, filters, 4 sorts, cursor pages |
| `GET /v1/movies/{id}` | One movie's details (public) |
| `POST /v1/movies/batch-get` | Up to 100 movies by id, in the requested order, plus `missing` |
| `GET /v1/genres` | Genres with movie counts |
| `GET /v1/languages` | Original languages in the catalog with counts |

## Develop (outside Docker)

```bash
cd services/catalog-service
uv sync                                   # create .venv with runtime + dev deps
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run pytest                             # unit tests (integration tests skip)

# against the Compose Postgres (docker compose up -d postgres):
cp .env.example .env                      # then set the real catalog_svc password
uv run alembic upgrade head
uv run uvicorn catalog_service.main:create_app --factory --reload --port 8002
RUN_INTEGRATION=1 uv run pytest tests/integration

# search latency on 5,000 synthetic movies (inside a rolled-back transaction):
uv run python tests/perf/search_benchmark.py --movies 5000
```

Use `127.0.0.1`, not `localhost`, in `DATABASE_URL`: on Windows `localhost` tries IPv6 first,
which Docker's port mapping may answer only after a timeout.

## Import commands

```bash
# inside Docker (after `docker compose up -d --build`):
docker compose exec catalog-service catalog import-fixtures
# or outside Docker, with .env set up:
uv run catalog import-fixtures                  # bundled fictional movies
uv run catalog import-fixtures --file my.json   # another file in the same format
```

* Loads the 30 **fictional** movies in `src/catalog_service/fixtures/movies.v1.json`
  (8 Telugu, 8 Hindi, 7 Tamil, 7 English). Made up by this project, so no licence issues.
* **Safe to run again**: movies are matched by their source id (`external_ids`), so a second
  run reports `0 inserted, 30 already up to date` and creates no duplicates.
* The whole file is validated first (shape + vocabulary codes); an invalid file is rejected
  with every problem listed and never touches the database.
* Each run is recorded in `import_runs` (status, counts, licence note). The movies are written
  all-or-nothing: if one fails, none of that run's changes are kept and the run is `failed`.
* Movies removed from the file are **not** deleted from the catalog (imports only add/update).

### Real films from Wikidata (CC0)

Why Wikidata and not TMDB: [docs/adr/0002](../../docs/adr/0002-movie-data-from-wikidata.md).

```bash
# from the repo root, with WIKIDATA_CONTACT=<your email or URL> in the root .env:
bash scripts/import-wikidata.sh --max-per-language 20 --dry-run   # fetch + check, no writes
bash scripts/import-wikidata.sh                                   # te,hi,ta,en x 1250
# outside Docker: uv run catalog import-wikidata [--languages te,en] [--max-per-language N]
```

* **Polite:** Wikimedia requires a contact in the User-Agent (without it: HTTP 403). The
  script passes `WIKIDATA_CONTACT` to this one command only; the running service never has
  it. One query at a time, ≥ 1 s apart; on 429/502/503/504 it waits (`Retry-After`, else
  2, 4, 8, 16 s) and gives up after 5 attempts. A 400 (our bug) or 403 is never retried.
* **What it takes:** per language, the films with the most Wikipedia editions
  (`sitelinks`), then details in batches of 50 (60-second service limit).
* **Mapping:** English title, else `mul`, else original-language label; native-script
  original titles; exact days → `release_date`, year-only → `release_year`; runtimes in
  minutes/seconds/hours; Wikidata genre labels → our 18 slugs (unmapped labels are
  reported); languages/countries outside our vocabulary dropped and reported; films
  labelled pornographic/erotic skipped; IMDb ids stored as `imdb` links (duplicates dropped).
* **Safe:** everything is fetched and checked first, then written in one all-or-nothing
  transaction; re-running updates in place (no duplicates); every run is recorded in
  `import_runs` with the CC0 licence note. No posters or ratings (Wikidata has none).

## Layout

```
src/catalog_service/
  api/            HTTP routes (thin) + response shapes
  domain/         pure rules: which source's number to show, poster URLs
  repositories/   SQL for reads (6 queries for any batch: no N+1)
  importing/      fixture reader (validation), idempotent writer, import-run bookkeeping
  fixtures/       our fictional movies (JSON)
  vocab/          copies of contracts/vocab (scripts/sync-vocab.sh; never edit by hand)
  cli.py          the `catalog` command
  models.py       ORM tables (migration 0002)
  readiness.py    readiness logic (pure, testable)
  request_context.py, logging_config.py, errors.py, settings.py, db.py
migrations/       Alembic (this service's database only)
tests/unit, tests/integration
```
