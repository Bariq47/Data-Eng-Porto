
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
>
> **Update 2026-11-05:** verifikasi DB menunjukkan unique index
> `articles_content_hash_key` pada `content_hash` **sudah ada**, sedangkan
> `article_url` belum punya unique index. Karena itu pendekatan
> `article_url` di atas tidak dipakai — gunakan Bagian 8.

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

------------------------------------------------------------------------

## 8. Perbaikan Dedup `staging.articles` — `ON CONFLICT (content_hash)` (Tahap 4)

> **Ditambahkan:** 2026-11-05.
> **Status:** rencana perbaikan yang menggantikan pendekatan `article_url`
> di Bagian 7.2–7.3. Belum diterapkan ke `transformation/cleaning.py`
> (file aktif masih memakai `ON CONFLICT (article_url)`).

### 8.1 Gejala

Menjalankan `python transformation/cleaning.py` berhenti di
`load_cleaned_data()` dengan:

```text
psycopg2.errors.InvalidColumnReference:
there is no unique or exclusion constraint matching the ON CONFLICT specification
```

Penyebab: `ON CONFLICT (article_url)` membutuhkan unique index/constraint
pada `article_url`, dan kolom itu belum punya.

### 8.2 Kondisi DB terverifikasi (2026-11-05)

```text
raw.articles               -> PK raw_id
staging.articles           -> PK article_id
                              UNIQUE content_hash (articles_content_hash_key)
                              (tidak ada unique index pada article_url)
analytics.daily_media_summary -> PK (report_date, source_name, category)
staging.articles rows      -> 0
```

Karena unique index `content_hash` sudah ada, tidak perlu DDL baru dan
tidak perlu unique index `article_url`.

### 8.3 Keputusan

Dedup memakai `content_hash` sesuai plan, bukan `article_url`:

- Hash = SHA-256 dari `normalized(title) + "|" + normalized(article_url)`.
- Normalisasi: `NFKC`, trim, lowercase, spasi beruntun → satu spasi.
- Panjang hash 64 karakter hex → cocok dengan `VARCHAR(64)`.
- Kombinasi judul + URL dipakai karena hash judul saja berisiko
  menandai dua artikel berbeda sebagai duplikat (lihat catatan di plan).

### 8.4 Perubahan `transformation/cleaning.py`

Tambahkan import dan helper di bagian atas:

```python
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

Isi `content_hash` di `clean_data()` dan hindari duplikat dalam satu batch:

```python
def clean_data(articles):
    cleaned_articles = []
    seen_hashes = set()

    for row in articles:
        raw_payload = row[0]
        if not isinstance(raw_payload, list):
            continue

        for article in raw_payload:
            if not isinstance(article, dict):
                continue

            title = (article.get("title") or "").strip()
            article_url = article.get("article_url") or article.get("url")
            if not article_url or not title:
                continue

            published_at = article.get("published_at")
            if not published_at and article.get("seendate"):
                published_at = gdelt_date_to_wib(article.get("seendate"))

            source_name = article.get("source_name") or "GDELT"

            content_hash = create_content_hash(title, article_url)
            if content_hash in seen_hashes:
                continue
            seen_hashes.add(content_hash)

            cleaned_articles.append({
                "source_name": source_name,
                "title": title,
                "description": article.get("description"),
                "article_url": article_url,
                "published_at": published_at,
                "content_hash": content_hash,
            })
    return cleaned_articles
```

Ubah INSERT agar memakai `content_hash` sebagai target konflik:

```python
def load_cleaned_data(conn, cleaned_articles):
    with conn.cursor() as cur:
        for article in cleaned_articles:
            cur.execute(
                """INSERT INTO staging.articles
                       (source_name, title, description, article_url,
                        published_at, content_hash)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   ON CONFLICT (content_hash) DO NOTHING""",
                (
                    article["source_name"],
                    article["title"],
                    article["description"],
                    article["article_url"],
                    article["published_at"],
                    article["content_hash"],
                ),
            )
    conn.commit()
```

### 8.5 Menjalankan

Dari root repo (agar import `conf` dan `gdelt_extractor` aman):

```powershell
python -m transformation.cleaning
```

### 8.6 Verifikasi

```sql
SELECT count(*) AS total,
       count(DISTINCT content_hash) AS distinct_hash
FROM staging.articles;

SELECT content_hash, count(*)
FROM staging.articles
GROUP BY 1 HAVING count(*) > 1;
```

Harapan: `total = distinct_hash`, query duplikat kosong. Jalankan script
dua kali — jumlah baris tidak boleh bertambah.

### 8.7 Catatan

- Dua URL berbeda dengan judul sama tetap dianggap artikel berbeda.
- URL sama dengan judul berubah dianggap berbeda; kalau ingin dedup
  murni per URL, hash cukup dari `article_url` saja.
- `content_hash` di DDL boleh `NULL`, tetapi kode baru selalu mengisinya.
  Setelah dipastikan tidak ada `NULL`, bisa dijadikan `NOT NULL`:

```sql
ALTER TABLE staging.articles ALTER COLUMN content_hash SET NOT NULL;
```
