# Langkah Selanjutnya — 2026-11-08

Dokumen ini menggantikan rencana di `docs/next_steps.md` (per 2026-11-05) dan
mencatat kondisi nyata working tree + DB saat ini.

## Status terverifikasi

- `staging.articles`: **197 baris**, `category` dan `keywords` sudah terisi
  (0 NULL), 197 `content_hash` unik.
- `analytics.daily_media_summary`: **0 baris** — refresh analytics belum ada.
- Belum ada tests, Prefect, dashboard, `README.md`, `.env.example`.
- Perubahan Tahap 4c masih **uncommitted** (`transformation/categorization.py`
  untracked, `cleaning.py` modified).
- `docs/status.md` masih menyebut `category` NULL dan `DO NOTHING`; dokumen itu
  belum mengikuti kode terbaru.

## Prioritas 1 — Rapikan Tahap 4c

1. Perbaiki bug di `transformation/cleaning.py`: `categorize_articles()` dan
   `extract_keyword()` saat ini menerima seluruh `article` (dict) sebagai
   argumen `description`. Ganti menjadi:

   ```python
   "category": categorize_articles(title, article.get("description")),
   "keywords": extract_keyword(title, article.get("description")),
   ```

   Dampak bug: keyword bisa cocok dari URL/metadata, bukan hanya judul +
   deskripsi.

2. Samakan nama fungsi dengan dokumentasi atau perbarui dokumentasinya.
   Kode aktual memakai `categorize_articles` / `extract_keyword`;
   `docs/categorization_changes.md` menulis `categorize_article` /
   `extract_keywords` (nama yang tidak ada).

3. Tambahkan pytest (belum terpasang) dan tes minimal:

   ```powershell
   .\venv\Scripts\python.exe -m pip install pytest
   ```

   - `create_content_hash()` stabil untuk input sama; beda URL → hash beda.
   - Dedup in-memory membuang hash ganda.
   - `categorize_articles()` memberi `"Lainnya"` saat tidak ada keyword cocok.
   - `extract_keyword()` mengembalikan list keyword yang benar.
   - `gdelt_date_to_wib()` mengonversi UTC → WIB dan aman untuk `None`.

4. Jalankan ulang dan pastikan tetap 197 baris:

   ```powershell
   .\venv\Scripts\python.exe transformation\cleaning.py
   ```

   ```sql
   SELECT count(*), count(DISTINCT content_hash)
   FROM staging.articles;
   ```

## Prioritas 2 — Tahap 5: refresh analytics

`analytics.daily_media_summary` sudah punya PK
`(report_date, source_name, category)`. Tambahkan fungsi refresh setelah load
staging, misalnya di `transformation/analytics.py` atau `cleaning.py`.

Karena tabel analytics adalah data turunan, lakukan **full refresh** dalam satu
transaksi. Upsert saja tidak menghapus grup lama saat kategori berubah.

```sql
DELETE FROM analytics.daily_media_summary;

INSERT INTO analytics.daily_media_summary
    (report_date, source_name, category, total_articles)
SELECT published_at::date,
       source_name,
       category,
       count(*)
FROM staging.articles
WHERE published_at IS NOT NULL
GROUP BY 1, 2, 3;
```

Kriteria selesai:

- `analytics.daily_media_summary` tidak kosong.
- `sum(total_articles)` = jumlah staging dengan `published_at IS NOT NULL`
  (saat ini 197).
- Menjalankan refresh dua kali tidak menggandakan baris.
- Tidak ada `report_date`/`source_name`/`category` NULL.

```sql
SELECT count(*), sum(total_articles)
FROM analytics.daily_media_summary;
```

## Prioritas 3 — Entrypoint pipeline

Buat satu entrypoint (`pipeline.py`, nanti dipindah ke `src/pipeline.py`) yang
menjalankan urutan:

```text
ingestion (opsional) -> cleaning staging -> refresh analytics
```

- `main.py` tetap khusus ingestion → `raw.articles`.
- `transformation/cleaning.py` tetap mengurus raw → staging.
- Pipeline memanggil keduanya berurutan dan mencetak ringkasan jumlah data.
- Jangan menambah Prefect dulu; selesaikan versi Python biasa agar mudah
  dites.

## Prioritas 4 — Orkestrasi Prefect

Setelah pipeline lurus:

1. `pip install prefect`.
2. Bungkus tiap tahap sebagai task; beri retry pada GDELT (429/timeout).
3. Buat flow di `flows/` yang menjalankan seluruh alur.
4. Pastikan kegagalan GDELT tidak membatalkan penyimpanan RSS.

## Prioritas 5 — Dashboard

Setelah analytics terisi:

1. `pip install streamlit`.
2. Buat `dashboard/app.py` yang membaca `analytics.daily_media_summary`.
3. Tampilkan tren harian per kategori dan distribusi per sumber.
4. Dashboard terakhir — jangan dikerjakan sebelum analytics stabil.

## Prioritas 6 — Keamanan, dokumentasi, struktur

- Perbaiki `.gitignore`: tambahkan `.env`, `venv/`, `*.pyc`, `__pycache__/`.
  Saat ini `.env` dan beberapa `.pyc` masih tracked.
- **Rotasi password DB** karena `.env` berisi kredensial asli dan sudah masuk
  git. Jangan pernah commit ulang nilainya.
- Buat `README.md` dan `.env.example` (placeholder, tanpa password asli).
- Perbarui `docs/status.md` agar Tahap 4c selesai dan Tahap 5 dimulai.
- Perbarui `docs/code_reference.md`: masih menyebut `main.py` kosong padahal
  sudah terisi.
- Simpan `requirements.txt` sebagai UTF-8 (file saat ini UTF-16LE BOM):

  ```powershell
  .\venv\Scripts\python.exe -m pip freeze | Out-File -Encoding utf8 requirements.txt
  ```

- Pindahkan kode ke struktur target (`src/ingestion`, `src/transformation`,
  `src/database`, `pipeline.py`) setelah alur stabil, bukan sebelum tes ada.

## Urutan eksekusi yang disarankan

1. Fix argumen `description` + tambah pytest + jalankan ulang cleaning.
2. Implementasi refresh analytics dan verifikasi 197 artikel teragregasi.
3. Buat entrypoint pipeline Python biasa.
4. Commit Tahap 4c + 5 (tanpa `.env`, `venv/`, `*.pyc`).
5. Prefect flow.
6. Dashboard Streamlit.
7. README, `.env.example`, rotasi password, rapikan struktur `src/`.

## Checklist

- [ ] Bug `description` di `cleaning.py` diperbaiki.
- [ ] Nama fungsi categorization konsisten dengan dokumentasi.
- [ ] pytest terpasang + tes dasar lulus.
- [ ] `analytics.daily_media_summary` terisi dan idempoten.
- [ ] Entrypoint pipeline Python biasa berjalan end-to-end.
- [ ] Prefect flow berjalan.
- [ ] Dashboard Streamlit berjalan.
- [ ] `.gitignore`, `README.md`, `.env.example` selesai.
- [ ] Password DB dirotasi dan `.env` tidak lagi tracked.
- [ ] `docs/status.md` dan `docs/code_reference.md` diperbarui.
