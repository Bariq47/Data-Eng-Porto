# Cara Menjalankan Code

Panduan menjalankan pipeline Media Intelligence & Monitoring di environment
lokal (Windows + PowerShell).

## Prasyarat

- Windows dengan virtual environment di `venv/` (Python 3.11.0).
- PostgreSQL berjalan di `localhost:5432`.
- Database `media_monitoring` dengan schema `raw`, `staging`, `analytics` dan
  tabel `raw.articles`, `staging.articles`, `analytics.daily_media_summary`.
- File `.env` di root berisi `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`,
  `DB_PASSWORD`. `DB_PASSWORD` wajib ada (tidak punya default).
- Dependency terpasang di venv: `requests`, `feedparser`, `psycopg2-binary`,
  `python-dotenv`, `SQLAlchemy`, `pytest`.
  `pandas`, `prefect`, dan `streamlit` **belum** terpasang.

Semua perintah dijalankan **dari root repo** (`D:\DQLab\custom\Data-Eng-Porto`).

## Ringkasan perintah

| Kebutuhan | Perintah |
|-----------|----------|
| Pipeline penuh (ingestion + staging + analytics) | `.\venv\Scripts\python.exe pipeline.py` |
| Pipeline penuh tanpa GDELT | `.\venv\Scripts\python.exe pipeline.py --rss-only` |
| Transformasi saja, tanpa network (pakai raw yang ada) | `.\venv\Scripts\python.exe pipeline.py --skip-ingestion` |
| Ingestion saja (RSS + GDELT) | `.\venv\Scripts\python.exe main.py` |
| Ingestion RSS saja | `.\venv\Scripts\python.exe main.py --rss-only` |
| Cleaning saja (raw -> staging) | `.\venv\Scripts\python.exe transformation\cleaning.py` |
| Refresh analytics saja | `.\venv\Scripts\python.exe transformation\analytics.py` |
| Smoke test GDELT | `.\venv\Scripts\python.exe gdelt_extractor.py` |
| Lihat bantuan CLI | `.\venv\Scripts\python.exe pipeline.py --help` |

## Detail perintah

### 1. Pipeline penuh

```powershell
.\venv\Scripts\python.exe pipeline.py
```

Urutan yang dijalankan:

1. Ingestion RSS + GDELT -> `raw.articles`.
2. Cleaning + dedup + kategorisasi -> `staging.articles`.
3. Refresh `analytics.daily_media_summary`.

Membutuhkan network dan bisa lambat jika GDELT membalas 429 (retry 30/60/120
detik). Jika ingin melewati GDELT:

```powershell
.\venv\Scripts\python.exe pipeline.py --rss-only
```

### 2. Transformasi saja (offline)

```powershell
.\venv\Scripts\python.exe pipeline.py --skip-ingestion
```

Tidak memanggil RSS/GDELT. Hanya membaca `raw.articles` yang sudah ada, lalu
membersihkan ke staging dan me-refresh analytics. Cocok untuk mengulang
transformasi atau menguji tanpa network.

### 3. Ingestion saja

```powershell
.\venv\Scripts\python.exe main.py
```

Menyimpan payload mentah per sumber ke `raw.articles`:

- `RSS` — payload hasil normalisasi extractor.
- `GDELT` — payload mentah dari API.

`raw.articles` tidak punya unique constraint, jadi setiap run menambah baris.
Itu wajar (raw = data asli untuk audit), bukan duplikasi di staging.

`main.py` tetap bisa dipakai sendiri; pipeline juga memanggil fungsi
`run_ingestion()` yang sama.

### 4. Cleaning saja

```powershell
.\venv\Scripts\python.exe transformation\cleaning.py
```

Membaca **semua** payload di `raw.articles`, melakukan validasi, dedup
`content_hash`, kategorisasi, lalu upsert ke `staging.articles`. Aman dijalankan
berulang karena memakai `ON CONFLICT (content_hash) DO UPDATE`.

### 5. Refresh analytics saja

```powershell
.\venv\Scripts\python.exe transformation\analytics.py
```

Melakukan full refresh `analytics.daily_media_summary` dari staging
(`DELETE` lalu `INSERT ... SELECT`) dalam satu transaksi.

### 6. Smoke test GDELT

```powershell
.\venv\Scripts\python.exe gdelt_extractor.py
```

Mencetak jumlah artikel dan 5 judul pertama. Berguna untuk mengecek endpoint
dan rate limit tanpa menyentuh database.

## Verifikasi hasil

Cara paling aman adalah scratch `.py` yang memakai `conf.get_connection()`
(PowerShell memotong quote SQL yang bersarang):

```python
from conf import get_connection

conn = get_connection()
cur = conn.cursor()
cur.execute("SELECT count(*), count(DISTINCT content_hash) FROM staging.articles")
print(cur.fetchone())
cur.execute("SELECT count(*), sum(total_articles) FROM analytics.daily_media_summary")
print(cur.fetchone())
conn.close()
```

Ekspektasi saat ini (data 2026-11-09):

| Pemeriksaan | Nilai |
|-------------|-------|
| `staging.articles` | 197 baris, 197 `content_hash` unik |
| `staging.articles` per sumber | ANTARA 84, CNN Indonesia 113 |
| `category` / `keywords` NULL | 0 |
| `analytics.daily_media_summary` | 21 baris |
| `sum(total_articles)` | 197 |

SQL manual (psql/pgAdmin):

```sql
SELECT count(*), count(DISTINCT content_hash)
FROM staging.articles;

SELECT count(*), sum(total_articles)
FROM analytics.daily_media_summary;

SELECT count(*) FILTER (
    WHERE report_date IS NULL OR source_name IS NULL OR category IS NULL
)
FROM analytics.daily_media_summary;
```

Menjalankan pipeline dua kali tidak boleh menambah jumlah baris staging maupun
analytics.

## Troubleshooting

- **GDELT 429 / lambat**: normal. `extract_gdelt()` retry 4x dengan backoff
  30/60/120 detik. Pakai `--rss-only` bila hanya ingin memverifikasi RSS/DB.
  Ingat `timespan` harus lowercase (`7d`).
- **CNN Indonesia 403**: jangan hapus browser User-Agent di `rss_extractor.py`.
- **Gagal koneksi DB / password kosong**: cek `.env` ada dan `DB_PASSWORD`
  terisi; `conf.py` sengaja gagal keras tanpa default.
- **`requirements.txt` aneh saat di-diff**: file ini UTF-16LE BOM. Saat menulis
  ulang pakai `.\venv\Scripts\python.exe -m pip freeze | Out-File -Encoding utf8 requirements.txt`.
- **Ingin reset data turunan**: `raw.articles` adalah sumber; staging dan
  analytics bisa dibangun ulang dengan `pipeline.py --skip-ingestion`.
- **Import error `conf`/`transformation`**: pastikan perintah dijalankan dari
  root repo, bukan dari dalam `transformation/`.

## Keamanan

`.env` saat ini **masih tracked di git dan berisi password asli**. Jangan
commit nilainya. Sebelum commit: tambahkan `.env` ke `.gitignore`,
`git rm --cached .env`, dan rotasi password DB.
