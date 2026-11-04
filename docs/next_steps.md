# Rencana ke Depan + Hint — Media Intelligence Pipeline

> Dokumen ini menjejaskan **langkah selanjutnya** setelah Tahap 3 (raw loading),
> lengkap dengan hint dan **code hint** untuk masing-masing. Tujuannya: Anda
> menulis kodenya sendiri, dokumen ini hanya menuntun.
> Status aktual: lihat `docs/status.md`. Arsitektur: `media_monitoring_pipeline_plan.md`.

## Peta besar (dari plan)

```text
extract_sources → load_raw_data → clean_and_standardize → deduplicate_articles
   → categorize_articles → validate_data → load_staging → refresh_analytics
```

Tahap 1–2 ✅ selesai. Tahap 3 🟡 (raw loading sudah dikode; perlu dijalankan
end-to-end). Sisa: Tahap 4–7.

------------------------------------------------------------------------

## Langkah 0 — Verifikasi Tahap 3 (lakukan dulu, sebelum lanjut)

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

------------------------------------------------------------------------

## Tahap 4 — Cleaning, Dedup, Categorization

Target: hasilkan `list[dict]` bersih + field `category` dan `content_hash`.
Rekomendasi lokasi: `src/transformation/` (lihat hint struktur di akhir).

### 4a. Cleaning & validasi field wajib

- `title`, `article_url`, `source_name` tidak boleh kosong.
- Normalisasi spasi, `strip()`.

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

### 4b. Dedup — `create_content_hash`

Plan menyarankan hash dari judul ternormalisasi. Ingat peringatan di plan:
hash judul saja bisa salah anggap dua artikel berbeda sebagai duplikat.

```python
# src/transformation/deduplication.py
import hashlib
import re

def create_content_hash(title):
    normalized = re.sub(r"\s+", " ", title.strip().lower())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def deduplicate_articles(articles):
    seen = set()
    unique = []
    for a in articles:
        h = create_content_hash(a["title"])
        if h in seen:
            continue
        seen.add(h)
        unique.append({**a, "content_hash": h})
    return unique
```

**Hint:**
- `content_hash` panjangnya **64 hex** (SHA-256) — cocok dengan `VARCHAR(64)`.
- Untuk versi lebih baik: gabungkan judul + sumber, atau URL ternormalisasi.
- Dedup di sini bersifat *in-memory*; dedup terhadap DB (idempotensi) baru
  muncul di Tahap 5 lewat `ON CONFLICT`.

### 4c. Categorization (rule-based)

```python
# src/transformation/categorization.py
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

### 5a. Tambah UNIQUE constraint pada `content_hash`

Plan/DBA Anda belum punya. **Wajib** untuk upsert. Jalankan sekali:

```sql
ALTER TABLE staging.articles
    ADD CONSTRAINT staging_articles_content_hash_key UNIQUE (content_hash);
```

**Hint:** kalau tabel sudah ada isi duplikat, `ALTER` bisa gagal — bereskan
dulu duplikatnya, atau buat index unik unik:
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

- [ ] Jalankan `main.py` end-to-end & verifikasi `raw.articles` (Tahap 3).
- [ ] `src/transformation/`: cleaning, `create_content_hash`, categorization (Tahap 4).
- [ ] Unique constraint `content_hash` (Tahap 5).
- [ ] Loader `staging` + `analytics` dengan upsert (Tahap 5).
- [ ] Prefect flow (Tahap 6).
- [ ] Dashboard Streamlit + `README.md`, `.gitignore`, `.env.example` (Tahap 7).
- [ ] `pip install pandas prefect streamlit` + `pip freeze > requirements.txt`.
