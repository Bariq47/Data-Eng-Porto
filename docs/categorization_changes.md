# Perbaikan: Integrasi Categorization + Keywords ke Staging

> Dibuat: 2026-11-08
> Status acuan: `docs/status.md` (Tahap 4c).
> Arsitektur: `media_monitoring_pipeline_plan.md`.
> Dokumen ini mencatat perbaikan konkret untuk mengisi `category` dan
> `keywords` pada `staging.articles` yang saat ini masih `NULL`.

## Ringkasan

`transformation/cleaning.py` sudah membaca `raw.articles`, membersihkan,
menghitung `content_hash`, dan memuat ke `staging.articles`. Karena itu
**jangan** membuat loader/reader baru. Categorization cukup ditambahkan ke
alur yang sudah ada:

1. Buat `transformation/categorization.py`.
2. Panggil `categorize_article()` dan `extract_keywords()` di `clean_data()`.
3. Sertakan `category` + `keywords` pada INSERT staging.
4. Ganti `ON CONFLICT ... DO NOTHING` menjadi `DO UPDATE` agar 197 baris
   lama ikut ter-backfill.

Pendekatan categorization adalah **rule-based keyword scoring**, bukan
machine learning (sesuai `media_monitoring_pipeline_plan.md:392-427`).

## Prasyarat

- `staging.articles` sudah punya kolom `category VARCHAR(100)` dan
  `keywords TEXT[]`.
- Unique index `content_hash` sudah ada (`articles_content_hash_key`).
- 197 baris staging saat ini punya `category = NULL`.

## Langkah 1 — Buat `transformation/categorization.py`

```python
CATEGORY_KEYWORDS = {
    "Politik": ["politik", "pemilu", "pemerintah", "parlemen", "partai"],
    "Ekonomi": ["ekonomi", "bisnis", "keuangan", "investasi", "pasar"],
    "Teknologi": ["teknologi", "inovasi", "digital", "software", "hardware"],
    "Olahraga": ["olahraga", "sepak bola", "basket", "tenis", "atlet"],
    "Kesehatan": ["kesehatan", "medis", "rumah sakit", "dokter", "penyakit"],
    "Pendidikan": ["pendidikan", "sekolah", "universitas", "guru", "siswa"],
    "Hiburan": ["hiburan", "film", "musik", "selebriti", "acara"],
    "Lingkungan": ["lingkungan", "alam", "polusi", "konservasi", "bencana"],
    "Kriminal": ["kriminalitas", "kejahatan", "polisi", "penjara", "kasus"],
    "Internasional": ["internasional", "dunia", "negara lain"],
}


def categorize_article(title, description=""):
    """Kembalikan kategori dengan skor keyword tertinggi, atau 'Lainnya'."""
    text = f"{title} {description or ''}".lower()
    scores = {
        category: sum(keyword in text for keyword in keywords)
        for category, keywords in CATEGORY_KEYWORDS.items()
    }
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "Lainnya"


def extract_keywords(title, description=""):
    """Kumpulkan semua keyword yang cocok untuk kolom TEXT[]."""
    text = f"{title} {description or ''}".lower()
    return sorted(
        {
            keyword
            for keywords in CATEGORY_KEYWORDS.values()
            for keyword in keywords
            if keyword in text
        }
    )
```

Catatan:
- `description` bisa `None`; selalu pakai `description or ""`.
- Fallback `"Lainnya"` wajib. Tanpa itu, `max()` mengembalikan kategori
  pertama (`"Politik"`) saat semua skor 0.
- `keywords` berupa `list[str]`; psycopg2 otomatis memetakannya ke `TEXT[]`.
  Tidak perlu `Json`.

## Langkah 2 — Import di `transformation/cleaning.py`

Tambahkan **setelah** `sys.path.append(...)`:

```python
from transformation.categorization import categorize_article, extract_keywords
```

## Langkah 3 — Ubah `clean_data()` (`cleaning.py:59`)

Sebelum `cleaned_articles.append(...)`, hitung kategori dan keywords.
Gunakan judul + deskripsi, bukan judul saja:

```python
            source_name = article.get("source_name") or "GDELT"
            description = article.get("description")

            cleaned_articles.append({
                "source_name": source_name,
                "title": title,
                "description": description,
                "article_url": article_url,
                "published_at": published_at,
                "category": categorize_article(title, description),
                "keywords": extract_keywords(title, description),
                "content_hash": content_hash,
            })
```

## Langkah 4 — Ubah `load_cleaned_data()` (`cleaning.py:73`)

```python
def load_cleaned_data(conn, cleaned_articles):
    with conn.cursor() as cur:
        for article in cleaned_articles:
            cur.execute(
                """INSERT INTO staging.articles
                       (source_name, title, description, article_url,
                        published_at, category, keywords, content_hash)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (content_hash)
                   DO UPDATE SET category = EXCLUDED.category,
                                 keywords = EXCLUDED.keywords
                """,
                (
                    article["source_name"],
                    article["title"],
                    article["description"],
                    article["article_url"],
                    article["published_at"],
                    article["category"],
                    article["keywords"],
                    article["content_hash"],
                ),
            )
    conn.commit()
```

**Mengapa `DO UPDATE`, bukan `DO NOTHING`?** Semua 197 baris sudah ada.
Dengan `DO NOTHING`, rerun tidak akan mengubah apa pun dan `category`
tetap `NULL`. `DO UPDATE SET category/keywords` sekaligus menjadi backfill
tanpa perlu menghapus staging.

## Langkah 5 — Jalankan dan verifikasi

```powershell
.\venv\Scripts\python.exe transformation\cleaning.py
```

```sql
SELECT category, count(*)
FROM staging.articles
GROUP BY 1
ORDER BY 2 DESC;

SELECT count(*) AS tanpa_kategori
FROM staging.articles
WHERE category IS NULL;
```

Ekspektasi:
- `tanpa_kategori` = `0`.
- Kategori `"Lainnya"` wajar untuk artikel yang tidak cocok.
- Jumlah baris tetap 197 (tidak ada duplikat baru).

## Kesalahan yang harus dihindari

| No | Kesalahan | Akibat |
|----|-----------|--------|
| 1 | `SELECT raw_payload FROM staging.articles` | Error: kolom tidak ada. `raw_payload` hanya di `raw.articles`. |
| 2 | Loader categorization terpisah yang membaca raw lagi | Duplikasi alur; rawan insert tanpa `content_hash`. |
| 3 | Tidak ada fallback `"Lainnya"` | Artikel tanpa keyword diberi kategori `"Politik"`. |
| 4 | `ON CONFLICT DO NOTHING` | 197 baris lama tetap `category = NULL`. |
| 5 | Memakai `published_at` mentah untuk GDELT | Raw GDELT memakai `seendate`; konversi sudah ditangani `clean_data()`. |
| 6 | Mengabaikan `content_hash` | Dedup/idempotensi staging rusak. |
| 7 | Hanya mencocokkan `title` | Banyak artikel tidak terklasifikasi; plan memakai judul + deskripsi. |
| 8 | Membuat list `category` terpisah | Redundan; cukup pakai key `CATEGORY_KEYWORDS`. |

## Status setelah perbaikan

- [ ] `transformation/categorization.py` dibuat.
- [ ] `clean_data()` menghasilkan `category` + `keywords`.
- [ ] INSERT staging menyertakan kedua kolom.
- [ ] Rerun `cleaning.py` sukses.
- [ ] Verifikasi SQL: tidak ada `category IS NULL`.
- [ ] `docs/status.md` diperbarui (Tahap 4c selesai).

Setelah Tahap 4c selesai, lanjut ke Tahap 5b/5c: load staging lengkap dan
refresh `analytics.daily_media_summary` dengan upsert.
