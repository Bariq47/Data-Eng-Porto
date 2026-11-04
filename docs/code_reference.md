# Referensi Kode — Extractor RSS & GDELT

Dokumen ini menjelaskan setiap file, fungsi, dan parameter pada modul ingestion
(`rss_extractor.py` dan `gdelt_extractor.py`). Tujuannya agar perubahan kode di
masa depan tetap konsisten dengan skema database dan rencana pipeline.

Untuk status pekerjaan, lihat `docs/status.md`.
Untuk arsitektur lengkap, lihat `media_monitoring_pipeline_plan.md`.

------------------------------------------------------------------------

## Konvensi skema output (WAJIB dipatuhi)

Semua extractor harus mengembalikan `list[dict]` dengan field yang **sama**,
agar `main.py` bisa menyatukan hasil tanpa penanganan khusus. Field ini juga
harus cocok dengan kolom `staging.articles`.

| Key | Tipe | Keterangan | Kolom DB terkait |
|-----|------|------------|------------------|
| `source_name` | `str` | Nama sumber, mis. `"ANTARA"` | `staging.articles.source_name` |
| `title` | `str` | Judul berita (wajib) | `staging.articles.title` |
| `description` | `str` \| `None` | Ringkasan, sudah dibersihkan dari HTML | `staging.articles.description` |
| `article_url` | `str` | URL artikel asli (wajib) | `staging.articles.article_url` |
| `published_at` | `str` \| `None` | Waktu publikasi, format `YYYY-MM-DD HH:MM:SS` **WIB** | `staging.articles.published_at` |

Catatan:

- `collected_at`, `category`, `keywords`, `content_hash` **tidak** diisi oleh
  extractor — diisi otomatis DB atau tahap transformation.
- Waktu disimpan dalam **WIB (UTC+7)** sesuai keputusan proyek.
- Field yang bertipe NOT NULL di DB (`source_name`, `title`, `article_url`)
  tidak boleh kosong/`None`.

------------------------------------------------------------------------

## `rss_extractor.py`

Bertanggung jawab mengambil artikel dari feed RSS (ANTARA, CNN Indonesia).
Feed bersifat XML/RSS 2.0; parsing menggunakan `feedparser`, tetapi pengambilan
HTTP diserahkan ke `requests` agar bisa memakai `timeout`.

### Feed yang digunakan

| Sumber | URL | Format `pubDate` |
|--------|-----|------------------|
| ANTARA | `https://www.antaranews.com/rss/terkini.xml` | RFC-822, `+0700` |
| CNN Indonesia | `https://www.cnnindonesia.com/rss` | RFC-822, `+0700` |

Fakta penting dari struktur feed (sudah diverifikasi):

- `title` CNN dibungkus `<![CDATA[...]]>`; `feedparser` sudah membuka CDATA
  otomatis.
- `description` **berisi tag HTML `<img>`** → harus dibersihkan sebelum
  dikembalikan.
- URL artikel ada di elemen `<link>`; `feedparser` memetakannya ke key `link`
  (bukan `article_url`).

### Konstanta

| Nama | Tipe | Keterangan |
|------|------|------------|
| `FEEDS` | `dict[str, str]` | Peta `nama_sumber → url_feed`. Tambahkan sumber baru di sini. |

### `_clean(text: str | None) -> str | None`

Membersihkan `description` RSS:

- menghapus seluruh tag HTML (`<img ...>`, dll.) dengan regex,
- merapikan spasi berlebih menjadi satu spasi,
- `strip()` hasil akhir,
- mengembalikan `None` jika input kosong.

Dipanggil untuk setiap `description` agar kolom `staging.description` bersih.

### `_parse_pubdate(entry) -> str | None`

Mengubah tanggal RSS menjadi string `YYYY-MM-DD HH:MM:SS` dalam **WIB**.

- Menggunakan `entry.published_parsed` (struct waktu UTC hasil parsing
  `feedparser`).
- Ditambah offset +7 jam, lalu diformat `strftime("%Y-%m-%d %H:%M:%S")`.
- Mengembalikan `None` bila tanggal tidak tersedia atau gagal di-parse.

Alasan: kolom DB `timestamp without time zone` tidak menerima string RFC-822
mentah (`"Tue, 03 Nov 2026 13:32:53 +0700"`), jadi harus dikonversi lebih dulu.

### `extract_rss(source_name: str, feed_url: str, timeout: int = 30) -> list[dict]`

Mengambil dan mem-parsing **satu** feed.

- Parameter:
  - `source_name` — label sumber yang disimpan ke output.
  - `feed_url` — URL feed RSS.
  - `timeout` — batas waktu HTTP (detik), default 30.
- Alur:
  1. `requests.get(feed_url, timeout=timeout)` lalu `raise_for_status()`.
  2. `feedparser.parse(response.content)`.
  3. Iterasi `feed.entries`; **lewati** entri tanpa `title` atau `link`
     (karena DB mewajibkan keduanya).
  4. Bangun `dict` dengan skema seragam di atas.
- Mengembalikan `list[dict]`.

**Kesalahan yang harus dihindari:**

- ❌ `entry.get("article_url")` → key ini tidak ada di feedparser, hasilnya
  selalu `None`. Gunakan `entry.get("link")`.
- ❌ Memakai `entry.get("published")` mentah → format RFC-822, tidak cocok
  dengan kolom `timestamp`.

### `extract_all_feeds(feeds: dict = FEEDS) -> list[dict]`

Mengambil **semua** feed di `FEEDS`.

- Parameter `feeds` bisa diganti untuk pengujian.
- Setiap feed dibungkus `try/except`: kegagalan satu sumber **tidak**
  menghentikan sumber lain (sesuai target Tahap 2 di rencana).
- Error dicetak ke stdout dengan prefix `[rss]`.
- Mengembalikan gabungan `list[dict]` dari semua feed.

### Contoh format satu item

```python
{
    "source_name": "ANTARA",
    "title": "Pertamina lewat RS Kapal layani operasi bedah gratis warga Kei Besar",
    "description": "Pertamina International Shipping (PIS) berkolaborasi ...",
    "article_url": "https://www.antaranews.com/berita/5828467/pertamina-...",
    "published_at": "2026-11-03 20:32:53",   # WIB
}
```

------------------------------------------------------------------------

## `gdelt_extractor.py`

Bertanggung jawab mengambil artikel dari **GDELT DOC 2.0 API** (full-text
search berita global).

### Endpoint & parameter

| Nama | Nilai |
|------|-------|
| `URL` | `https://api.gdeltproject.org/api/v2/doc/doc` |
| `PARAMS["query"]` | `("PAL Indonesia" OR "PT PAL")` |
| `PARAMS["mode"]` | `artlist` |
| `PARAMS["format"]` | `json` |
| `PARAMS["maxrecords"]` | `200` |
| `PARAMS["timespan"]` | `3m` |

Fakta penting GDELT (sudah diverifikasi):

- URL di atas adalah endpoint kanonik; sudah benar.
- `timespan` **harus lowercase** (`3m`), bukan `3M`.
- API **hanya** bisa mencari mundur maksimal **3 bulan**. Untuk target window
  1 tahun, pipeline harus dijalankan berkala dan hasilnya diakumulasi ke DB
  (raw/staging), bukan lewat satu request.
- `maxrecords` default 75, maksimal 250. Nilai 200 dipakai di sini.
- **Rate limit: 1 request / 5 detik.** Request lebih cepat dibalas HTTP 429.
- `query` tanpa operator diperlakukan sebagai frasa eksak; gunakan `OR` di
  dalam tanda kurung untuk mencari variasi nama.

### `extract_gdelt(params: dict = PARAMS, retries: int = 3, timeout: int = 30) -> list[dict]`

Mengambil daftar artikel dari GDELT dan mengembalikannya sebagai `list[dict]`.

- Parameter:
  - `params` — query params GDELT (default `PARAMS`).
  - `retries` — jumlah maksimal percobaan (default 3).
  - `timeout` — batas waktu HTTP per percobaan (detik), default 30.
- Alur penanganan status:
  - **200** → `response.json()`, kembalikan `data.get("articles", [])`.
    Jika body bukan JSON → `RuntimeError`.
  - **429** → tunggu `5 * attempt` detik (backoff 5s, 10s, ...) lalu coba
    lagi. Ini penanganan rate limit GDELT.
  - **status lain** → `response.raise_for_status()`.
- Jika semua `retries` habis karena 429 → `RuntimeError`.

**Perubahan field:** output mentah GDELT (`title`, `url`, `seendate`,
`domain`) **perlu dinormalkan** ke skema seragam (`source_name`, `title`,
`description`, `article_url`, `published_at`) saat disatukan di `main.py`.

Pemetaan yang disarankan:

| Field GDELT | → Field seragam | Catatan |
|-------------|-----------------|---------|
| `title` | `title` | langsung |
| `url` | `article_url` | langsung |
| `seendate` | `published_at` | format `YYYYMMDDTHHMMSSZ` (UTC) → konversi ke WIB |
| `domain` | (opsional) | bisa jadi bagian `source_name`, mis. `"GDELT:<domain>"` |
| — | `source_name` | set tetap `"GDELT"` |
| — | `description` | GDELT tidak menyediakan ringkasan → `None` |

### Blok `if __name__ == "__main__"`

Menjalankan `extract_gdelt()`, mencetak jumlah artikel dan 5 judul pertama
beserta `seen_date`. Berguna untuk uji cepat endpoint.

------------------------------------------------------------------------

## Rencana `main.py`

`main.py` masih kosong. Rencana isinya:

1. Panggil `extract_all_feeds()` dan `extract_gdelt()`.
2. Normalkan output GDELT ke skema seragam.
3. Gabungkan semua artikel menjadi satu `list[dict]`.
4. Serahkan ke tahap berikutnya (load raw → cleaning → dst.).

Belum diimplementasikan.
