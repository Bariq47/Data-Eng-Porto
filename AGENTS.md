# AGENTS.md

Media Intelligence & Monitoring pipeline: ingest news metadata from RSS (ANTARA,
CNN Indonesia) and the GDELT API, clean/dedupe into PostgreSQL, categorize, then
aggregate. Architecture/schema/dedup rules: `media_monitoring_pipeline_plan.md`.
Per-function notes: `docs/code_reference.md` (stale). Trust the code and the DB
over the docs.

## Current state (2026-11-10)

- Stages 1–5 implemented. Stages 1–4c are committed (`1da260c`); stage 5 and the
  ingestion refactor are **uncommitted** in the working tree: new `pipeline.py`
  and `transformation/analytics.py`, `main.py` now exposes `run_ingestion()`,
  `cleaning.py` passes `description` (old dict-arg bug fixed), `requirements.txt`
  adds pytest, plus untracked `docs/how_to_run.md` /
  `docs/changes_ingestion_pipeline.md` / `docs/next_steps_2026-11-08.md`.
- DB verified 2026-11-10: `staging.articles` = 197 rows (CNN Indonesia 113,
  ANTARA 84), 197 unique `content_hash`, 0 NULL `category`/`keywords`;
  `raw.articles` = 2 RSS + 2 GDELT payload rows; `analytics.daily_media_summary`
  = 21 rows, `sum(total_articles)` = 197, all `report_date` = 2026-11-05.
- `pipeline.py --skip-ingestion` is idempotent: staging stays 197 and analytics
  is full-refreshed (`DELETE` + `INSERT ... SELECT`) back to 21/197.
- Stages 6–7 not done: no Prefect, dashboard, tests, `README.md`, or
  `.env.example`. pytest is installed but there are zero test files/config.
- Layout is still flat (`rss_extractor.py`, `gdelt_extractor.py`, `conf.py`,
  `main.py`, `pipeline.py`, `transformation/`). The `src/...` tree in the plan
  is the target, not current.
- Current docs: `docs/how_to_run.md` and `docs/changes_ingestion_pipeline.md`
  match the code. `docs/status.md`, `docs/code_reference.md`, and
  `docs/next_steps_2026-11-08.md` are stale (they still say analytics is empty,
  the description bug exists, or Python 3.13 / `DO NOTHING`).

## Commands

- Run from repo root with the Windows venv, Python 3.11.0:
  `.\venv\Scripts\python.exe <script>`.
- Full pipeline (ingestion → staging → analytics):
  `.\venv\Scripts\python.exe pipeline.py`
  - `--rss-only` skips GDELT during ingestion.
  - `--skip-ingestion` rebuilds staging/analytics from existing `raw.articles`
    with no network.
- Ingestion only → `raw.articles`: `.\venv\Scripts\python.exe main.py`
  (`--rss-only` skips GDELT).
- Cleaning only: `.\venv\Scripts\python.exe transformation\cleaning.py`
- Analytics only: `.\venv\Scripts\python.exe transformation\analytics.py`
- GDELT-only smoke test: `.\venv\Scripts\python.exe gdelt_extractor.py`
- Inspect the DB with `conf.get_connection()` in a scratch `.py` file run from
  repo root; PowerShell one-liners mangle nested SQL quotes.
- No linter/formatter/typechecker configured. pytest is installed but no tests
  exist; run `.\venv\Scripts\python.exe -m pytest` after adding them.

## Environment

- `venv/` is Windows layout, **Python 3.11.0**. Stale `*.cpython-313.pyc` files
  may remain on disk; ignore them (gitignored).
- Installed: `requests`, `feedparser`, `psycopg2-binary`, `python-dotenv`,
  `SQLAlchemy`, `pytest`. **Not installed**: `pandas`, `prefect`, `streamlit` —
  don't import them in current code paths.
- `requirements.txt` is **UTF-16LE with BOM**. `pip freeze > requirements.txt`
  recreates that; prefer
  `.\venv\Scripts\python.exe -m pip freeze | Out-File -Encoding utf8 requirements.txt`.

## Critical repo gotchas

- `.env` is **tracked in git and contains a real DB password**. `.gitignore`
  ignores `venv/`, `__pycache__/`, `*.py[cod]`, but **not `.env`**. Before
  committing: add `.env` to `.gitignore`, `git rm --cached .env`, and rotate the
  exposed password. Never commit secrets.
- `conf.py` intentionally has **no default for `DB_PASSWORD`** — it fails hard
  if `.env` is missing. Don't add a silent fallback.
- `.env` uses `KEY = value` with spaces around `=`; `python-dotenv` tolerates it.
- PostgreSQL DB `media_monitoring` on `localhost:5432`; schemas `raw` / `staging`
  / `analytics`. `raw.articles` stores one JSONB payload per run/source and uses
  `source_name` values `"RSS"` / `"GDELT"`; `staging.articles.source_name` holds
  outlet names (`ANTARA`, `CNN Indonesia`, `GDELT`).
- `raw.articles` has **no unique constraint** — rerunning ingestion appends rows;
  expected, not a bug. `staging.articles.content_hash` has unique index
  `articles_content_hash_key`; staging loads rely on it.
- `pipeline.py` imports `run_ingestion` from `main.py`; keep `main.py` import-safe
  (CLI/connection only under `if __name__ == "__main__"`).
- Standalone scripts prepend the repo parent to `sys.path` so `conf`,
  `gdelt_extractor`, and `transformation.*` import; always run them from repo
  root, not from inside `transformation/`.

## Data conventions

- `published_at` is always **WIB (UTC+7)** as `YYYY-MM-DD HH:MM:SS`. RSS gives
  RFC-822 `+0700`; GDELT is UTC `YYYYMMDDTHHMMSSZ` and must go through
  `gdelt_extractor.gdelt_date_to_wib()`. DB columns are `timestamp without time
  zone`; GDELT dates can still be `NULL`, and analytics excludes NULL
  `published_at`.
- Extractors return the same keys: `source_name`, `title`, `description`,
  `article_url`, `published_at`. GDELT stays raw in `raw.articles`;
  `main.py:normalize_gdelt()` only maps it for the uniform schema/count, while
  `cleaning.py` handles raw `url`/`seendate` itself.
- GDELT: `timespan` **must be lowercase** (`7d`), API reaches back only ~3
  months, rate limit ~1 request / 15 s (code comment; stale docs say 5 s).
  `extract_gdelt()` retries 4× with 30/60/120 s backoff on 429 and raises
  `RuntimeError`; `main.py` catches that and still saves RSS. A 1-year window
  must accumulate via periodic runs.
- CNN Indonesia blocks default python-requests (403); `rss_extractor.py` sets a
  browser User-Agent. Keep it.
- Actual category taxonomy lives in `CATEGORY_KEYWORDS` (10 categories,
  fallback `"Lainnya"`): Politik, Ekonomi, Teknologi, Olahraga, Kesehatan,
  Pendidikan, Hiburan, Lingkungan, Kriminal, Internasional. The plan's MVP list
  differs; the code is current. Actual function names are
  `categorize_articles` / `extract_keyword` — `docs/categorization_changes.md`
  uses `categorize_article` / `extract_keywords`, which don't exist.
- `create_content_hash()` normalizes title+URL (NFKC, lowercase, whitespace
  collapsed) before SHA-256; changing that normalization changes dedup identity.
- Code identifiers stay English (`extract_rss`, `create_content_hash`,
  `categorize_articles`) even though docs/prose are Indonesian.
- Target structure: `src/ingestion`, `src/transformation`, `src/database`,
  `src/pipeline.py`, `flows/`, `sql/`, `dashboard/`, `tests/`. Prioritize
  ingestion → transformation → database → pipeline; dashboard last.
