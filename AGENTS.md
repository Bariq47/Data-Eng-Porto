# AGENTS.md

Media Intelligence & Monitoring Data Pipeline — a data-engineering portfolio project
that ingests news metadata from RSS feeds (ANTARA, CNN Indonesia) and the GDELT API,
then cleans, dedupes, categorizes, and aggregates it in PostgreSQL.

## Current state (mid-scaffold — verify before assuming)

The stage-by-stage truth lives in `docs/status.md`; per-function docs in
`docs/code_reference.md`. `media_monitoring_pipeline_plan.md` is the architecture
source of truth (DB schema, categories, dedup hash, target layout). Update
`docs/status.md` when you finish a stage.

- Root is **flat**: `rss_extractor.py`, `gdelt_extractor.py`, `conf.py`, `main.py`,
  `docs/`. The `src/ ingestion/...` tree in the plan is the *target*, not the
  current layout.
- `gdelt_extractor.py`: working `extract_gdelt()` (429 backoff, timeout) + 
  `gdelt_date_to_wib()`. Returns **raw** GDELT dicts (`title`/`url`/`seendate`/`domain`).
- `rss_extractor.py`: `extract_rss()` / `extract_all_feeds()` use the correct
  feedparser key `link` and the `source_name`/`published_at` fields, and convert
  to WIB. The "known bugs" once listed here are fixed — don't cite them.
- `conf.py`: the DB connection module — `get_connection()` via psycopg2, reading
  `.env` via `python-dotenv`. `DB_PASSWORD` has **no default** and fails hard if
  `.env` is unreadable; that is intentional, don't add a silent fallback.
- `main.py`: wired up — `normalize_gdelt()` maps GDELT output to the uniform
  schema, `load_raw()` inserts the **raw** payload per source into `raw.articles`
  as JSONB (`psycopg2.extras.Json`), and `__main__` runs both extractors and loads.
  Nothing transforms/loads `staging` or `analytics` yet (Stages 4–5).
- PostgreSQL DB `media_monitoring` exists with schemas `raw` / `staging` /
  `analytics` and tables matching the plan. Data load is implemented but **not yet
  verified end-to-end** in `raw.articles`.
- `requirements.txt` exists. Still absent: `.gitignore`, `.env.example`,
  `README.md`, `tests/`; not a git repo (no `.git`).

## Environment

- Python virtualenv at `venv/` (Windows layout, Python 3.13). Run directly:
  `.\venv\Scripts\python.exe main.py`; PowerShell activate is `venv\Scripts\activate`.
- Installed in `venv`: `requests`, `feedparser`, `sqlalchemy`, `psycopg2-binary`,
  `python-dotenv`. NOT installed: `pandas`, `prefect`, `streamlit` — don't import
  them in current code paths. When adding a dep: install into `venv`, then
  `pip freeze > requirements.txt`.
- No test runner, linter, formatter, or type checker is set up. Quick smoke checks:
  `.\venv\Scripts\python.exe gdelt_extractor.py` (GDELT endpoint) and `main.py`
  (needs network + local PostgreSQL). RSS feeds are the only other smoke test —
  there is no `rss_extractor.py` `__main__` block.

## Config gotchas

- `.env` uses `KEY = value` **with spaces around `=`** (e.g. `DB_HOST = localhost`).
  `python-dotenv` tolerates this; hand-rolled parsers may not — don't assume a no-space
  format.
- `.env` contains a **real DB password** — never commit it. Create `.env.example`
  (placeholders) and `.gitignore` before any `git init`.
- DB target: PostgreSQL `media_monitoring` on `localhost:5432`; full DDL is in the plan
  doc.
- `staging.articles.content_hash` has **no** unique constraint/index yet — add one for
  dedup/upsert in the load stage.

## Conventions

- **`published_at` is stored in WIB (UTC+7)** across all sources. RSS feeds give
  RFC-822 with `+0700`; GDELT gives UTC (`YYYYMMDDTHHMMSSZ`) and must be converted to
  WIB via `gdelt_date_to_wib()`. DB columns are `timestamp without time zone`, so
  convert before insert. Format is the string `YYYY-MM-DD HH:MM:SS`.
- All extractors return the same keys: `source_name`, `title`, `description`,
  `article_url`, `published_at` (see `docs/code_reference.md`). GDELT normalization
  happens in `main.py:normalize_gdelt()` — keep raw GDELT shape in the extractor.
- GDELT API limits: `timespan` **must be lowercase** (`3m`), API only reaches back
  3 months, and rate limit is 1 request / 5 s. A 1-year window requires periodic
  runs accumulated in the DB, not a single request.
- Plan doc and much prose are in **Indonesian**; keep code identifiers in English to
  match the planned module names (`extract_rss`, `create_content_hash`,
  `categorize_article`).
- Target structure (per plan): `src/ingestion`, `src/transformation`, `src/database`,
  `src/pipeline.py`, `flows/`, `sql/`, `dashboard/`, `docs/`, `tests/`. Prioritize
  ingestion → transformation → database → pipeline; dashboard last.
- Testing is not set up; the plan expects `tests/test_transformation.py`. If you add
  tests, pick and record a runner (pytest is the natural fit) rather than assuming one.
