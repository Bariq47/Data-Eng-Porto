# Rencana ke Depan + Hint — Media Intelligence Pipeline

> Dokumen ini merangkum **langkah selanjutnya** setelah Tahap 4a/4b (cleaning +
> dedup), lengkap dengan hint dan **code hint** untuk masing-masing. Tujuannya:
> Anda menulis kodenya sendiri, dokumen ini hanya menuntun.
> Terakhir diperbarui: 2026-11-05.
> Status aktual: lihat `docs/status.md`. Arsitektur: `media_monitoring_pipeline_plan.md`.

## Peta besar (dari plan)

```text
extract_sources → load_raw_data → clean_and_standardize → deduplicate_articles
   → categorize_articles → validate_data → load_staging → refresh_analytics
```

Tahap 1–3 ✅ (raw loading terverifikasi; GDELT masih sering 429).
Tahap 4 🟡 — cleaning + dedup `content_hash` selesai, categorization belum.
Sisa: Tahap 4c, 5, 6, 7.

------------------------------------------------------------------------

## Langkah 0 — Verifikasi Tahap 3 ✅ (selesai 2026-11-05)

Jalankan pipeline penuh, lalu cek DB.

```powershell
.\venv\Scripts\python.exe main.py
```

```sql
-- jalankan di psql / pgAdmin
SELECT source_name, count(*), max(ingested_at)
FROM raw.articles
GROUP BY source_name;
```

**Hint:** kalau `count` nol atau error koneksi:
- Pastikan `.env` terbaca (`DB_PASSWORD` kini tanpa default → gagal keras bila kosong).
- Pastikan tabel `raw.articles` ada.
- Ingat: menjalankan ulang akan **menambah baris** (tidak ada unique constraint
  di `raw.articles`) — ini wajar, bukan bug.

**Hasil verifikasi 2026-11-05:**
- `raw.articles`: 4 paket payload (satu baris = satu run/sumber).
- `staging.articles`: **197 baris** — ANTARA 84, CNN Indonesia 113.
- Semua 197 baris punya `content_hash` unik; `category` masih `NULL`.
- GDELT masih 0 artikel karena 429 → isi staging saat ini hanya RSS.

------------------------------------------------------------------------

## Ringkasan langkah selanjutnya (urut)

1. **Tahap 4c — categorization + keywords.** Implementasikan
   `categorization.py`, hitung `category` dan `keywords` untuk artikel baru,
   lalu backfill 197 baris staging yang sudah ada.
2. **Tahap 5b — load staging lengkap.** Sertakan `category` dan `keywords`
   pada INSERT/UPDATE staging; tetap `ON CONFLICT (content_hash) DO NOTHING`.
3. **Tahap 5c — refresh analytics.** Isi `analytics.daily_media_summary`
   dari staging dengan upsert, filter `published_at IS NOT NULL`.
4. **Tahap 6 — Prefect.** Bungkus alur extract → raw → clean → staging →
   analytics jadi satu flow; retry untuk GDELT.
5. **Tahap 7 — Dashboard & dokumentasi.** Streamlit + `README.md`,
   `.gitignore`, `.env.example`.
6. **Perbaikan GDELT (paralel).** Tangani `ReadTimeout` di
   `extract_gdelt()` dan simpan hasil RSS walau GDELT gagal.

------------------------------------------------------------------------

## Tahap 4 — Cleaning, Dedup, Categorization 🟡

Target: hasilkan `list[dict]` bersih + field `category` dan `content_hash`.
**Lokasi aktual:** `transformation/cleaning.py` (belum dipindah ke `src/`).
Rekomendasi target akhir: `src/transformation/` (lihat hint struktur di akhir).

### 4a. Cleaning & validasi field wajib ✅

- `title`, `article_url`, `source_name` tidak boleh kosong.
- Normalisasi spasi, `strip()`.
- **Status:** diimplementasikan di `transformation/cleaning.py`
  (`clean_data()`), sudah menghasilkan 197 baris staging.

```python
# src/transformation/cleaning.py
def clean_article(article):
    """Validasi & rapikan satu artikel. Kembalikan None bila tidak valid."""
    title = (article.get("title") or "").strip()
    url = (article.get("url") or article.get("article_url") or "").strip()
    source = (article.get("source_name") or "").strip()
    if not title or not url or not source:
        return None
    return {
        "source_name": source,
        "title": title,
        "description": article.get("description"),
        "article_url": url,
        "published_at": article.get("published_at"),
    }


def clean_articles(articles):
    cleaned = []
    for a in articles:
        c = clean_article(a)
        if c:
            cleaned.append(c)
    return cleaned
```

**Hint:** perhatikan GDELT sudah dinormalisasi (memakai `article_url`),
RSS juga. Jadi `article.get("url")` di atas hanya untuk jaga-jaga bila Anda
memakai data mentah.

### 4b. Dedup — `create_content_hash` ✅

Plan menyarankan hash dari judul ternormalisasi, tetapi hash judul saja bisa
salah menganggap dua artikel berbeda sebagai duplikat. Implementasi aktual
memakai **judul + URL**:

```python
# transformation/cleaning.py
import hashlib
import re
import unicodedata

_WS = re.compile(r"\s+")

def _normalize(text):
    text = unicodedata.normalize("NFKC", text or "")
    return _WS.sub(" ", text.strip().lower())

def create_content_hash(title, article_url):
    normalized = f"{_normalize(title)}|{_normalize(article_url)}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
```

Di `clean_data()`, hash dihitung setelah `title`/`article_url` lolos validasi,
lalu `seen_hashes` membuang duplikat dalam satu batch. Saat load:

```sql
INSERT INTO staging.articles
    (source_name, title, description, article_url, published_at, content_hash)
VALUES (%s, %s, %s, %s, %s, %s)
ON CONFLICT (content_hash) DO NOTHING
```

**Hasil 2026-11-05:** 197 baris masuk, 197 `content_hash` unik.

**Hint:**
- `content_hash` panjangnya **64 hex** (SHA-256) — cocok dengan `VARCHAR(64)`.
- Dedup *in-memory* mencegah duplikat dalam satu batch; dedup terhadap DB
  (idempotensi saat dijalankan ulang) ditangani `ON CONFLICT`.

### 4c. Categorization (rule-based) ⬅ berikutnya

Saat ini `category` dan `keywords` di `staging.articles` masih `NULL` untuk
semua 197 baris. Langkah konkret:

1. Buat `transformation/categorization.py` berisi `CATEGORY_KEYWORDS`,
   `categorize_article()`, dan `extract_keywords()`.
2. Panggil keduanya di `clean_data()` dan tambahkan `category` + `keywords`
   ke dict hasil.
3. Ubah INSERT staging agar menyertakan `category` dan `keywords`.
4. Backfill baris lama dengan `UPDATE` (atau hapus staging lalu jalankan ulang
   dari raw — aman karena `content_hash` unik).
5. Verifikasi: `SELECT category, count(*) FROM staging.articles GROUP BY 1;`
   tidak boleh ada `NULL`, dan kategori `"Lainnya"` wajar untuk artikel yang
   tidak cocok.

```python
# transformation/categorization.py
CATEGORY_KEYWORDS = {
    "Infrastruktur": ["jalan", "jembatan", "pelabuhan", "proyek"],
    "Transportasi": ["kereta", "kapal", "penerbangan", "transportasi"],
    "Energi": ["listrik", "energi", "bbm", "migas"],
    "Ekonomi": ["ekonomi", "investasi", "perdagangan"],
    "Teknologi": ["digital", "teknologi", "aplikasi", "ai"],
}


def categorize_article(title, description=""):
    text = f"{title} {description or ''}".lower()
    for category, keywords in CATEGORY_KEYWORDS.items():
        if any(k in text for k in keywords):
            return category
    return "Lainnya"
```

**Hint:**
- `description` bisa `None` → pakai `description or ""` agar tidak error.
- Untuk "keywords" di `staging.articles` (tipe `TEXT[]`), kumpulkan kata kunci
  yang cocok:
  ```python
  def extract_keywords(title, description="", category=None):
      text = f"{title} {description or ''}".lower()
      kws = [k for kws in CATEGORY_KEYWORDS.values() for k in kws if k in text]
      return sorted(set(kws))
  ```
- Satu berita bisa relevan ke banyak kategori; untuk MVP ambil satu (sesuai plan).

### 4d. Fungsi transformasi pembungkus

```python
# src/transformation/__init__.py (atau pipeline.py)
from .cleaning import clean_articles
from .deduplication import deduplicate_articles
from .categorization import categorize_article, extract_keywords

def transform_articles(articles):
    cleaned = clean_articles(articles)
    unique = deduplicate_articles(cleaned)
    for a in unique:
        a["category"] = categorize_article(a["title"], a.get("description"))
        a["keywords"] = extract_keywords(a["title"], a.get("description"))
    return unique
```

------------------------------------------------------------------------

## Tahap 5 — Load Staging & Analytics

### 5a. UNIQUE constraint `content_hash` ✅

Sudah ada di DB dan terverifikasi 2026-11-05 (index
`articles_content_hash_key` pada `staging.articles(content_hash)`), jadi
tidak perlu DDL lagi. Kalau di environment lain belum ada:

```sql
ALTER TABLE staging.articles
    ADD CONSTRAINT staging_articles_content_hash_key UNIQUE (content_hash);
```

**Hint:** kalau tabel sudah ada isi duplikat, `ALTER` bisa gagal — bereskan
dulu duplikatnya, atau buat index unik:
```sql
CREATE UNIQUE INDEX IF NOT EXISTS staging_articles_content_hash_idx
    ON staging.articles (content_hash);
```

### 5b. Upsert ke `staging.articles`

```python
# src/database/loader_staging.py
def load_staging(conn, articles):
    with conn.cursor() as cur:
        for a in articles:
            cur.execute(
                """
                INSERT INTO staging.articles
                    (source_name, title, description, article_url,
                     published_at, category, keywords, content_hash)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (content_hash) DO NOTHING
                """,
                (
                    a["source_name"], a["title"], a["description"],
                    a["article_url"], a["published_at"], a["category"],
                    a["keywords"], a["content_hash"],
                ),
            )
    conn.commit()
```

**Hint:**
- `ON CONFLICT (...) DO NOTHING` = idempotensi (aman dijalankan berulang).
  Bila ingin memperbarui data lama, pakai `DO UPDATE SET ...`.
- Kolom `keywords` bertipe `TEXT[]`; psycopg2 otomatis mengubah `list[str]`
  Python menjadi array PostgreSQL — **tidak** perlu `Json` untuk ini.
- `published_at` harus string `"YYYY-MM-DD HH:MM:SS"` atau `None` (bukan
  objek datetime campur) — konsisten dengan yang dihasilkan extractor.

### 5c. Refresh `analytics.daily_media_summary`

```python
def refresh_analytics(conn):
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO analytics.daily_media_summary
                (report_date, source_name, category, total_articles)
            SELECT DATE(published_at), source_name, category, COUNT(*)
            FROM staging.articles
            WHERE published_at IS NOT NULL
            GROUP BY DATE(published_at), source_name, category
            ON CONFLICT (report_date, source_name, category)
            DO UPDATE SET total_articles = EXCLUDED.total_articles
        """)
    conn.commit()
```

**Hint:** `EXCLUDED` merujuk nilai yang *akan* dimasukkan → pola upsert
agregat. Jangan lupa filter `published_at IS NOT NULL` karena `DATE(NULL)`
= `NULL` dan melanggar `NOT NULL` pada `report_date`.

------------------------------------------------------------------------

## Tahap 6 — Orchestration Prefect

Rangkaikan task sesuai diagram plan.

```python
# flows/media_pipeline.py
from prefect import flow, task

@task(retries=3, retry_delay_seconds=10)
def extract_sources():
    return {"rss": extract_all_feeds(), "gdelt": extract_gdelt()}

@task
def run_transform(raw):
    ...
    return transform_articles(...)

@flow(name="media-monitoring")
def media_pipeline():
    raw = extract_sources()
    staging_rows = run_transform(raw)
    load_staging(conn, staging_rows)
    refresh_analytics(conn)

if __name__ == "__main__":
    media_pipeline()
```

**Hint:**
- `from prefect import flow, task` (API Prefect 2/3). `prefect` belum terpasang →
  `pip install prefect`.
- Bungkus `extract_gdelt` dengan retry karena rentan HTTP 429.
- Jalankan manual dulu; setelah stabil, set jadwal (`cron="*/30 * * * *"`).
- **Penting:** koneksi DB sebaiknya tidak dibuat sekali di level flow lalu
  dipakai lintas task — buka/tutup per task agar tidak ada state menggantung.

------------------------------------------------------------------------

## Tahap 7 — Dashboard & Dokumentasi

```python
# dashboard/app.py
import streamlit as st
import pandas as pd
from sqlalchemy import create_engine   # atau psycopg2 + pd.read_sql

engine = create_engine(f"postgresql+psycopg2://{USER}:{PW}@{HOST}:{PORT}/{DB}")

st.title("Media Intelligence Monitoring")
df = pd.read_sql("SELECT * FROM analytics.daily_media_summary ORDER BY report_date", engine)

st.metric("Total berita", int(df["total_articles"].sum()))
st.line_chart(df, x="report_date", y="total_articles")
```

**Hint:**
- Untuk pandas, `pd.read_sql` memerlukan engine SQLAlchemy **atau** koneksi
  psycopg2 (DBAPI). Kalau tetap ingin konsisten psycopg2:
  ```python
  pd.read_sql("SELECT ...", get_connection())
  ```
- Jalankan: `streamlit run dashboard/app.py`.
- Dokumentasi yang masih kurang: `README.md`, diagram arsitektur, data
  dictionary, `.gitignore`, `.env.example`.

------------------------------------------------------------------------

## Hint struktur folder (refactor bertahap)

Saat ini loader & transformasi masih di root `main.py`. Target plan:

```text
src/
  ingestion/        # pindahkan rss_extractor.py, gdelt_extractor.py
  transformation/   # cleaning.py, deduplication.py, categorization.py
  database/         # connection.py (dari conf.py), loader_raw.py, loader_staging.py
  pipeline.py       # main.py pindah ke sini
flows/              # media_pipeline.py (Prefect)
sql/                # DDL: staging constraint, dsb.
tests/              # test_transformation.py (pytest)
dashboard/          # app.py
```

**Hint:**
- Setelah pindah ke `src/`, impor berubah, mis. `from src.database.connection import get_connection`.
- Tambahkan `__init__.py` di tiap folder `src/`.
- Pindahkan **bertahap**, satu modul per langkah, dan jalankan ulang `main.py`
  tiap selesai agar tidak ada regresi.
- Setelah masuk `src/`, `main.py` di root bisa cukup jadi *thin entrypoint*:
  ```python
  from src.pipeline import run
  if __name__ == "__main__":
      run()
  ```

------------------------------------------------------------------------

## Checklist progres

- [x] Jalankan `main.py` end-to-end & verifikasi `raw.articles` (Tahap 3) —
      GDELT masih 0 karena 429, RSS berhasil.
- [x] Cleaning + `create_content_hash` + dedup + load staging (Tahap 4a/4b) —
      197 baris, 197 hash unik.
- [x] Unique constraint `content_hash` (Tahap 5a).
- [ ] Categorization + keywords + backfill staging (Tahap 4c).
- [ ] Loader staging menyertakan `category`/`keywords` (Tahap 5b).
- [ ] Refresh `analytics.daily_media_summary` dengan upsert (Tahap 5c).
- [ ] Prefect flow (Tahap 6).
- [ ] Dashboard Streamlit + `README.md`, `.gitignore`, `.env.example` (Tahap 7).
- [ ] `pip install pandas prefect streamlit` + `pip freeze > requirements.txt`.
