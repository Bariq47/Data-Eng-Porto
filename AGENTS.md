# AGENTS.md

Media Intelligence & Monitoring pipeline: ingest news metadata from RSS (ANTARA,
CNN Indonesia) and the GDELT API, clean/dedupe into PostgreSQL, then categorize
and aggregate. Architecture/schema/dedup rules:
`media_monitoring_pipeline_plan.md`. Per-function notes: `docs/code_reference.md`.
Stage truth: `docs/status.md` — but it currently lags the working tree, so trust
the code and the DB over the docs. Update `docs/status.md` when a stage finishes.

## Current state (2026-11-08)

- Stages 1–3 done: ingestion + raw loading verified (`raw.articles` populated).
- Stage 4a/4b done: `transformation/cleaning.py` does cleaning, SHA-256
  `content_hash` (title+URL, NFKC/lowercase/whitespace-normalized), in-memory
  dedup, and loads `staging.articles`.
- Stage 4c is implemented in the working tree but **uncommitted**:
  `transformation/categorization.py` is untracked and `cleaning.py` is modified.
  DB verified: 197 rows, 0 NULL `category`, 0 NULL `keywords`, 197 unique
  hashes. `load_cleaned_data()` now uses `ON CONFLICT (content_hash) DO UPDATE`
  to backfill `category`/`keywords`, so rerunning `cleaning.py` is safe.
- Known bug in that work: `clean_data()` calls
  `categorize_articles(title, article)` / `extract_keyword(title, article)` —
  the second arg should be `article.get("description")`, not the article dict.
  It runs today (the dict stringifies into the search text) but can match
  keywords from URLs/metadata. Fix when touching categorization.
- Stage 5 not done: `analytics.daily_media_summary` is empty; no staging→
  analytics refresh.
- Stages 6–7 not done: no Prefect, dashboard, tests, `README.md`, or
  `.env.example`.
- Layout is still flat (`rss_extractor.py`, `gdelt_extractor.py`, `conf.py`,
  `main.py`, `transformation/`). The `src/...` tree in the plan is the target.
- All stage-4c changes are uncommitted; `git status` is noisy (see gotchas).

## Commands

- Run Python directly (Windows venv, Python 3.11.0):
  `.\venv\Scripts\python.exe <script>`.
- Full ingestion → `raw.articles`: `.\venv\Scripts\python.exe main.py`
  (needs network + local PostgreSQL; add `--rss-only` to skip GDELT).
- Clean/categorize/load staging:
  `.\venv\Scripts\python.exe transformation\cleaning.py`
  Run from repo root; scripts prepend the parent dir to `sys.path` so
  `conf`/`gdelt_extractor` and `transformation.categorization` import.
- GDELT-only smoke test: `.\venv\Scripts\python.exe gdelt_extractor.py`.
- Inspect the DB with `conf.get_connection()`; prefer a scratch `.py` file over
  PowerShell one-liners because nested SQL quotes are mangled.
- No test runner, linter, formatter, or typechecker is configured. If adding
  tests, choose and document a runner (pytest is the plan's choice).

## Environment

- `venv/` is Windows layout, **Python 3.11.0**. Ignore tracked `*.cpython-313.pyc`
  artifacts; Python invalidates mismatched caches.
- Installed: `requests`, `feedparser`, `psycopg2-binary`, `python-dotenv`,
  `SQLAlchemy`. **Not installed**: `pandas`, `prefect`, `streamlit` — don't
  import them in current code paths.
- `requirements.txt` is **UTF-16LE with BOM** (written by PowerShell `>`).
  `pip freeze > requirements.txt` recreates that; prefer
  `pip freeze | Out-File -Encoding utf8 requirements.txt`.

## Critical repo gotchas

- `.env` is **tracked in git and contains a real DB password**. The untracked
  `.gitignore` only ignores `__pycache__/`; `.env`, `venv/`, and tracked `.pyc`
  files are not ignored. Before committing: add `.env`, `venv/`, `*.pyc` to
  `.gitignore`, untrack `.env`/`.pyc`, and rotate the exposed password. Never
  commit secrets.
- `conf.py` intentionally has **no default for `DB_PASSWORD`** — it fails hard if
  `.env` is missing. Don't add a silent fallback.
- `.env` uses `KEY = value` with spaces around `=`; `python-dotenv` tolerates it.
- PostgreSQL DB `media_monitoring` on `localhost:5432`; schemas `raw` / `staging`
  / `analytics` exist. `raw.articles` stores one JSONB payload per run/source and
  uses `source_name` values `"RSS"` / `"GDELT"`; `staging.articles.source_name`
  holds outlet names (`ANTARA`, `CNN Indonesia`, `GDELT`).
- `raw.articles` has **no unique constraint** — rerunning ingestion appends rows;
  expected, not a bug. `staging.articles.content_hash` has unique index
  `articles_content_hash_key`; staging loads rely on it.

## Data conventions

- `published_at` is always **WIB (UTC+7)** as `YYYY-MM-DD HH:MM:SS`. RSS gives
  RFC-822 `+0700`; GDELT is UTC `YYYYMMDDTHHMMSSZ` and must go through
  `gdelt_extractor.gdelt_date_to_wib()`. DB columns are `timestamp without time
  zone`; GDELT dates can still be `NULL`.
- Extractors return the same keys: `source_name`, `title`, `description`,
  `article_url`, `published_at`. GDELT stays raw in the extractor;
  `main.py:normalize_gdelt()` maps it for the uniform schema (but
  `raw.articles` stores the raw GDELT payload; `cleaning.py` handles `url`/
  `seendate` itself).
- GDELT: `timespan` **must be lowercase** (`7d`), API reaches back only ~3
  months, rate limit ~1 request / 15 s. `extract_gdelt()` retries 4× with
  30/60/120 s backoff on 429 and raises `RuntimeError`; `main.py` catches that
  and still saves RSS. A 1-year window must accumulate via periodic runs.
- CNN Indonesia blocks default python-requests (403); `rss_extractor.py` sets a
  browser User-Agent. Keep it.
- Actual category taxonomy lives in `CATEGORY_KEYWORDS` (10 categories,
  fallback `"Lainnya"`): Politik, Ekonomi, Teknologi, Olahraga, Kesehatan,
  Pendidikan, Hiburan, Lingkungan, Kriminal, Internasional. The plan's MVP
  list differs; the code is current. Actual function names are
  `categorize_articles` / `extract_keyword` — `docs/categorization_changes.md`
  uses `categorize_article` / `extract_keywords`, which don't exist.
- Code identifiers stay English (`extract_rss`, `create_content_hash`,
  `categorize_articles`) even though docs/prose are Indonesian.
- Target structure: `src/ingestion`, `src/transformation`, `src/database`,
  `src/pipeline.py`, `flows/`, `sql/`, `dashboard/`, `tests/`. Prioritize
  ingestion → transformation → database → pipeline; dashboard last.
