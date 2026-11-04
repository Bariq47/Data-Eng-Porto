
------------------------------------------------------------------------

## 7. Referensi Referensi Perbaikan — `clean_data` dari `raw.articles` (Tahap 4, belum dipakai)

> **Catatan:** bagian ini hanya dokumentasi/referensi untuk draf
> `get_data` / `clean_data` / `load_cleaned_data` yang belum masuk
> `main.py` asli. Draf tersebut **tidak boleh dipakai apa adanya**
> karena ada 4 bug fatal (lihat tabel di bawah) yang bikin crash
> atau data RSS hilang. Versi yang sudah diperbaiki ada di bawah —
> jadikan ini acuan, bukan mini-pipeline utuh.

### 7.1 Kenapa draf awal bermasalah

Saat `load_raw()` di `main.py` jalan, ada **dua bentuk** payload yang
disimpan ke `raw.articles`:

```python
# RSS -> SUDAH seragam (dari rss_extractor, lihat _clean dan _parse_pubdate)
load_raw(conn, "RSS", None, rss_articles)
# {"source_name":"ANTARA", "title":"...", "description":"...",
#  "article_url":"https://...", "published_at":"2026-11-03 20:32:53"}

# GDELT -> MASIH MENTAH (dari gdelt_extractor, belum dinormalisasi)
load_raw(conn, "GDELT", GDELT_URL, gdelt_raw)
# {"title":"...", "url":"https://...", "seendate":"20261103T133253Z",
#  "domain":"..."}
```

`clean_data()` draf lama hanya paham bentuk GDELT (`url`/`seendate`),
sehingga:

| No | Gejala | Akar masalah | Dampak |
|----|--------|--------------|--------|
| 1 | Semua RSS terbuang diam-diam | `article.get("url")` → `None` untuk RSS (RSS pakai `article_url`), langsung `continue` | `staging` hanya berisi GDELT |
| 2 | Crash `invalid input syntax for type timestamp` | `published_at` diisi mentah dari `seendate` (`"20261103T133253Z"`) tanpa konversi `gdelt_date_to_wib()` | INSERT gagal, `staging` kosong |
| 3 | Crash `null value violates not null constraint` | `source_name` dari `article.get("source_name")` → `None` untuk GDELT raw (tidak punya field itu) | INSERT gagal, padahal kolom `NOT NULL` |
| 4 | Crash `there is no unique constraint matching the given keys` | `ON CONFLICT (article_url)` dipakai tapi `staging.articles` belum punya unique index di `article_url` | INSERT gagal sebelum sempat jalan |
| 5 | Hitungan "raw" membingungkan | `SELECT raw_payload` mengembalikan 1 baris = 1 **paket** (array), bukan 1 artikel | `len(rows)` bukan jumlah artikel; isi paket tidak terhitung |

### 7.2 Prasyarat DB (wajib sekali, sebelum pakai `ON CONFLICT`)

`docs/status.md` mencatat `content_hash` belum punya unique constraint
(Tahap 5). Untuk draf `load_cleaned_data` yang pakai `article_url`
sebagai konflik, buat index-nya **sekali** di psql sebelum menjalankan:

```sql
CREATE UNIQUE INDEX IF NOT EXISTS staging_articles_article_url_idx
ON staging.articles (article_url);
```

> Target akhir per plan bukan `article_url` tapi `content_hash`
> (`VARCHAR(64)` unik untuk dedup Tahap 4). Kalau nanti sudah pakai
> `content_hash`, ganti `ON CONFLICT (article_url)` menjadi
> `ON CONFLICT (content_hash) DO NOTHING` dan buat unique index di
> `content_hash`.

### 7.3 Versi yang sudah diperbaiki (referensi, bukan implementasi aktif)

```python
from conf import get_connection
from gdelt_extractor import gdelt_date_to_wib

# cleaning data dari raw.articles
def get_data(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT raw_payload FROM raw.articles")
        return cur.fetchall()  # [(payload1,), (payload2,), ...]

def clean_data(rows):
    cleaned = []
    for (raw_payload,) in rows:  # unpack tuple 1-kolom
        if not isinstance(raw_payload, list):
            continue
        for article in raw_payload:
            if not isinstance(article, dict):
                continue

            title = (article.get("title") or "").strip()
            # RSS pakai "article_url", GDELT raw pakai "url"
            article_url = article.get("article_url") or article.get("url")
            if not title or not article_url:
                continue

            # RSS sudah WIB "YYYY-MM-DD HH:MM:SS",
            # GDELT masih "YYYYMMDDTHHMMSSZ" (UTC) -> konversi ke WIB
            published_at = article.get("published_at")
            if not published_at and article.get("seendate"):
                published_at = gdelt_date_to_wib(article.get("seendate"))

            # RSS sudah punya source_name ("ANTARA"/"CNN Indonesia"),
            # GDELT raw tidak punya -> fallback
            source_name = article.get("source_name") or "GDELT"

            cleaned.append({
                "source_name": source_name,
                "title": title,
                "description": article.get("description"),
                "article_url": article_url,
                "published_at": published_at,
            })
    return cleaned

def load_cleaned_data(conn, cleaned_articles):
    with conn.cursor() as cur:
        for a in cleaned_articles:
            cur.execute(
                """INSERT INTO staging.articles
                       (source_name, title, description, article_url, published_at)
                   VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (article_url) DO NOTHING""",
                (a["source_name"], a["title"], a["description"],
                 a["article_url"], a["published_at"])
            )
    conn.commit()

if __name__ == "__main__":
    conn = get_connection()
    try:
        rows = get_data(conn)
        cleaned = clean_data(rows)
        load_cleaned_data(conn, cleaned)
        print(f"Total paket raw: {len(rows)}")
        print(f"Total artikel bersih: {len(cleaned)}")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
```

### 7.4 Kapan ini dipakai

- **Bukan** bagian dari `main.py` asli saat ini — murni referensi untuk
  Tahap 4 (cleaning dari `raw.articles` menuju `staging.articles`).
- Urutan pakai: (1) buat unique index `article_url` sekali (Bagian
  7.2), (2) baru jalankan versi di Bagian 7.3.
- Langkah berikutnya sesuai `docs/next_steps.md`: ambil dari
  `raw.articles` (bukan dari memori `all_articles`), dedup pakai
  `content_hash`, lalu upsert ke `staging` + agregat ke `analytics`.
