# AGENTS.md

Media Intelligence & Monitoring pipeline: ingest news metadata from RSS (ANTARA,
CNN Indonesia) and the GDELT API, clean/dedupe into PostgreSQL, then categorize
and aggregate. Stage-by-stage truth: `docs/status.md`. Per-function docs:
`docs/code_reference.md`. Architecture/schema/dedup rules:
`media_monitoring_pipeline_plan.md`. Update `docs/status.md` when a stage finishes.

## Current state (2026-11-08)

- Stages 1–3 done: ingestion + raw loading verified (`raw.articles` populated).
- Stage 4a/4b done: `transformation/cleaning.py` does cleaning, SHA-256
  `content_hash` (title+URL), in-memory dedup, and loads `staging.articles`
  (197 rows, all unique; ANTARA 84, CNN 113, GDELT 0 due to 429).
- Stage 4c **in progress and broken**: `transformation/categorization.py`
  (untracked) is a WIP — `get_data()` wrongly queries `SELECT raw_payload FROM
  staging.articles` (no such column; `raw_payload` only exists in `raw.articles`),
  `categorize_data()` has no `return`, and keywords are not computed. Do not wire
  it in as-is. Intended design (and pitfalls to avoid) is in
  `docs/categorization_changes.md`.
- `category`/`keywords` are still `NULL`; `load_cleaned_data()` still inserts only
  6 columns with `ON CONFLICT (content_hash) DO NOTHING`, so a rerun will not
  backfill existing rows. `docs/categorization_changes.md` calls for `DO UPDATE`.
- Stages 5–7 not done: no analytics refresh, Prefect orchestration, dashboard,
  tests, README, `.gitignore`, `.env.example`.
- Root is still flat: `rss_extractor.py`, `gdelt_extractor.py`, `conf.py`,
  `main.py`, plus `transformation/`. The `src/ingestion/...` tree in the plan is
  the *target*, not the current layout.

## Commands

- Run Python directly (Windows venv): `.\venv\Scripts\python.exe <script>`.
- Full ingestion → `raw.articles`: `.\venv\Scripts\python.exe main.py`
  (needs network + local PostgreSQL; add `--rss-only` to skip GDELT).
- Clean/load staging: `.\venv\Scripts\python.exe transformation\cleaning.py`
  (reads all of `raw.articles`; safe to rerun via `ON CONFLICT DO NOTHING`).
  Run from repo root — scripts prepend the parent dir to `sys.path` to import
  root-level `conf`/`gdelt_extractor`.
- GDELT-only smoke test: `.\venv\Scripts\python.exe gdelt_extractor.py`.
- No test runner, linter, formatter, or typechecker is configured. If adding
  tests, choose and document a runner (pytest is the plan's choice) rather than
  assuming one exists.

## Environment

- `venv/` is Windows layout, **Python 3.11.0** (some committed `.pyc` are 3.13
  artifacts — ignore them; Python invalidates mismatched caches).
- Installed: `requests`, `feedparser`, `psycopg2-binary`, `python-dotenv`,
  `SQLAlchemy`. **Not installed**: `pandas`, `prefect`, `streamlit` — don't
  import them in current code paths.
- `requirements.txt` is UTF-16LE (BOM) because it was written with PowerShell
  `>`. `pip freeze > requirements.txt` will recreate that; prefer
  `pip freeze | Out-File -Encoding utf8 requirements.txt` if pip must read it.

## Critical repo gotchas

- **`.env` is already tracked in git and contains the real DB password**, and
  there is no `.gitignore`. Before any further commit: add `.gitignore` (at
  minimum `.env`, `venv/`, `__pycache__/`, `*.pyc`), untrack `.env` and `.pyc`,
  and rotate the password if it was pushed. Never commit secrets.
- `conf.py` intentionally has **no default for `DB_PASSWORD`** — it fails hard if
  `.env` is missing. Don't add a silent fallback.
- `.env` uses `KEY = value` with spaces around `=`; `python-dotenv` tolerates it.
- PostgreSQL DB `media_monitoring` on `localhost:5432`; schemas `raw` / `staging`
  / `analytics` already exist. Full DDL and table shapes: plan doc and
  `docs/status.md`.
- `raw.articles` has **no unique constraint** — rerunning ingestion appends rows
  (one JSONB payload per source/run); this is expected, not a bug.
- `staging.articles.content_hash` **does** have a unique index
  (`articles_content_hash_key`); staging loads rely on `ON CONFLICT DO NOTHING`.

## Data conventions

- `published_at` is always **WIB (UTC+7)** as the string `YYYY-MM-DD HH:MM:SS`.
  RSS is RFC-822 `+0700`; GDELT is UTC `YYYYMMDDTHHMMSSZ` and must go through
  `gdelt_extractor.gdelt_date_to_wib()`. DB columns are `timestamp without time
  zone`.
- All extractors return the same keys: `source_name`, `title`, `description`,
  `article_url`, `published_at`. GDELT stays raw in the extractor;
  `main.py:normalize_gdelt()` maps it to the uniform schema.
- GDELT limits: `timespan` **must be lowercase** (`7d`), API reaches back only
  ~3 months, rate limit ~1 request / 15 s. `extract_gdelt()` retries 4× with
  30/60/120 s backoff on 429 and raises `RuntimeError`; `main.py` catches that
  and still saves RSS. A 1-year window must accumulate via periodic runs.
- CNN Indonesia blocks default python-requests (403); `rss_extractor.py` sets a
  browser User-Agent. Keep it.
- Code identifiers stay English (`extract_rss`, `create_content_hash`,
  `categorize_article`) even though docs/prose are Indonesian.
- Category taxonomy is inconsistent: the plan's MVP set is Infrastruktur,
  Transportasi, Energi, Ekonomi, Teknologi (+ `"Lainnya"`), while the WIP
  `categorization.py` and `docs/categorization_changes.md` use a broader
  10-category set (Politik, Olahraga, Kesehatan, …). Confirm the intended set
  before finalizing categorization.
- Target structure: `src/ingestion`, `src/transformation`, `src/database`,
  `src/pipeline.py`, `flows/`, `sql/`, `dashboard/`, `tests/`. Prioritize
  ingestion → transformation → database → pipeline; dashboard last.
