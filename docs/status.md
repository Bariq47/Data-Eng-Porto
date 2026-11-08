# Status Proyek — Media Intelligence & Monitoring Data Pipeline

> Terakhir diperbarui: 2026-11-05
> Sumber kebenaran arsitektur: `media_monitoring_pipeline_plan.md` (root).

Dokumen ini mencatat **sampai tahap mana pekerjaan berjalan**. Perbarui setiap
kali menyelesaikan satu tahap.

## Ringkasan tahap

| Tahap | Deskripsi | Status |
|-------|-----------|--------|
| 1 | Setup project & environment | ✅ Selesai |
| 2 | Ingestion (RSS + GDELT) | ✅ Selesai |
| 3 | Database & raw loading | 🟡 Sebagian |
| 4 | Cleaning, dedup, categorization | 🟡 Sebagian |
| 5 | Load staging & analytics | 🔴 Belum |
| 6 | Orchestration Prefect | 🔴 Belum |
| 7 | Dashboard & dokumentasi | 🟡 Sebagian |

Keterangan: ✅ selesai · 🟡 sebagian · 🔴 belum.

------------------------------------------------------------------------

## Tahap 1 — Setup Project & Environment ✅

**Sudah:**

- Virtual environment `venv/` (Windows layout, Python 3.13).
- `.env` berisi kredensial DB (`DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`,
  `DB_PASSWORD`). Format penulisan: `KEY = value` (pakai spasi).
- Dependency terpasang di `venv`: `requests`, `feedparser`, `sqlalchemy`,
  `psycopg2-binary`, `python-dotenv`. `requirements.txt` sudah dibuat.
- `conf.py`: koneksi PostgreSQL via **psycopg2** (`get_connection()`),
  membaca kredensial dari `.env` lewat `python-dotenv`.

**Belum (masuk Tahap 7):**

- Belum ada `.gitignore`, `.env.example`, `README.md`.
- Bukan repo git (belum di-`git init`).

**Catatan risiko:** `.env` memuat password DB asli → jangan di-commit.

------------------------------------------------------------------------

## Tahap 2 — Ingestion ✅

**Sudah:**

- `gdelt_extractor.py`: `extract_gdelt()` berjalan (rate limit 429 + backoff,
  timeout). Ditambah `gdelt_date_to_wib()` — konversi `seendate`
  (`YYYYMMDDTHHMMSSZ` UTC) → WIB, aman untuk input kosong.
- `rss_extractor.py`: `extract_rss()` dan `extract_all_feeds()` sudah
  memakai key yang benar (`link`) dan field seragam (`source_name`,
  `published_at`), membersihkan HTML dari `description`, dan mengonversi
  tanggal ke WIB. Satu sumber gagal tidak menghentikan sumber lain.
- `main.py`: `normalize_gdelt()` menyeragamkan output GDELT (rename
  `url`→`article_url`, `description=None`, null guard `title`/`url`).

**Keputusan waktu:** semua `published_at` disimpan dalam **WIB (UTC+7)**.

**Belum:**

- Akumulasi lintas waktu untuk target window 1 tahun (API GDELT hanya 3 bulan
  ke belakang → harus dijalankan berkala + simpan ke DB).
- GDELT sesekali 429 beruntun walau `maxrecords=200` (batas: 1 request / 15 dtk
  per IP). Ditangani dengan backoff eksponensial 30s→60s→120s + `retries=4`
  di `extract_gdelt()`; bila tetap gagal, `main.py` melewati GDELT.
  Mode `--rss-only` tersedia untuk memverifikasi RSS/DB terlebih dahulu.

------------------------------------------------------------------------

## Tahap 3 — Database & Raw Loading 🟡

**Sudah:**

- Database PostgreSQL `media_monitoring` sudah dibuat.
- Schema `raw`, `staging`, `analytics` sudah dibuat.
- Tabel sudah sesuai rencana (diverifikasi via `\d`):
  - `raw.articles`
  - `staging.articles`
  - `analytics.daily_media_summary`
- Module koneksi DB ada di `conf.py` (`get_connection()`, psycopg2).
  Diuji → koneksi berhasil.
- `main.py` punya `load_raw()` (insert ke `raw.articles` dengan
  `psycopg2.extras.Json`) dan blok `__main__` yang memanggil kedua extractor,
  menormalisasi GDELT, dan menyimpan payload **mentah** per sumber.

**Belum:**

- Data GDELT belum termuat ke `raw.articles` — `main.py` beberapa kali gagal di
  tahap ini karena 429 beruntun walau `retries` sudah ditambah. Payload RSS
  sudah terbukti termuat (run 2026-11-04: RSS 150 artikel, GDELT 0).
  Verifikasi penuh: jalankan `python main.py` saat GDELT tidak 429, lalu cek
  `SELECT source_name, count(*) FROM raw.articles GROUP BY 1;`.
- `content_hash` belum punya UNIQUE constraint / index (dibutuhkan untuk
  dedup/upsert di tahap 5).
- Belum ada struktur `src/database/` (loader masih di root `main.py`).

**Struktur tabel aktif:**

```text
raw.articles
  raw_id       bigint PK
  source_name  varchar(100) NOT NULL
  source_url   text
  raw_payload  jsonb NOT NULL
  ingested_at  timestamp DEFAULT CURRENT_TIMESTAMP

staging.articles
  article_id   bigint PK
  source_name  varchar(100) NOT NULL
  title        text NOT NULL
  description  text
  article_url  text NOT NULL
  published_at timestamp
  collected_at timestamp DEFAULT CURRENT_TIMESTAMP
  category     varchar(100)
  keywords     text[]
  content_hash varchar(64)

analytics.daily_media_summary
  report_date    date NOT NULL
  source_name    varchar(100) NOT NULL
  category       varchar(100) NOT NULL
  total_articles integer NOT NULL
```

------------------------------------------------------------------------

## Tahap 4 — Cleaning, Dedup, Categorization 🟡

**Sudah:**

- `transformation/cleaning.py`: `get_data()`, `clean_data()`,
  `load_cleaned_data()`.
- Validasi `title`/`article_url`, normalisasi sumber, dan konversi tanggal
  GDELT → WIB.
- `create_content_hash()` = SHA-256 dari `title|article_url` (NFKC,
  lowercase, spasi dirapikan).
- Dedup in-memory (`seen_hashes`) + `ON CONFLICT (content_hash) DO NOTHING`.
- Hasil 2026-11-05: `staging.articles` **197 baris, 197 hash unik**
  (ANTARA 84, CNN Indonesia 113; GDELT 0 karena 429).

**Belum:**

- Categorization rule-based: kolom `category` dan `keywords` masih `NULL`.
- Backfill 197 baris staging yang sudah ada.
- File masih di `transformation/`, belum dipindah ke `src/transformation/`.

## Tahap 5 — Load Staging & Analytics 🔴

Unique index `content_hash` sudah ada (`articles_content_hash_key`). Belum:
menyertakan `category`/`keywords` saat load staging dan refresh
`analytics.daily_media_summary` dengan upsert.

## Tahap 6 — Orchestration Prefect 🔴

Belum dimulai. `prefect` belum dipasang.

## Tahap 7 — Dashboard & Dokumentasi 🟡

**Sudah:**

- `AGENTS.md` (panduan agent, root).
- `docs/status.md` (dokumen ini).
- `docs/code_reference.md` (penjelasan kode/function).
- `docs/code_changes.md` (penjelasan per baris untuk perubahan sesi raw loading).
- `docs/next_steps.md` (rencana ke depan + hint + code hint).
- `media_monitoring_pipeline_plan.md` (rencana asli).

**Belum:**

- `README.md`, diagram arsitektur, data dictionary, screenshot dashboard.
- Dashboard Streamlit (`dashboard/app.py`) belum ada.

------------------------------------------------------------------------

## Langkah berikutnya (urutan disarankan)

1. Tahap 4c: implementasikan categorization + `keywords`, lalu backfill 197
   baris `staging.articles` yang `category`-nya masih `NULL`.
2. Tahap 5b: sertakan `category`/`keywords` pada load staging dan tetap
   upsert via `ON CONFLICT (content_hash) DO NOTHING`.
3. Tahap 5c: refresh `analytics.daily_media_summary` dengan upsert.
4. Tahap 6: bungkus pipeline dengan Prefect.
5. Tahap 7: dashboard Streamlit + `README.md`, `.gitignore`, `.env.example`.
6. Perbaiki `extract_gdelt()` agar `ReadTimeout` ditangani dan RSS tetap
   tersimpan walau GDELT gagal.
7. Rapikan struktur ke `src/database/`, `src/transformation/` (loader dan
   transformasi masih di root/`transformation/`).
