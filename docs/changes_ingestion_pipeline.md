# Perubahan Kode — Ingestion Function & Pipeline Orchestrator

> Tanggal: 2026-11-09
> Cakupan: refactor `main.py`, penyesuaian `pipeline.py`, dan entrypoint
> `transformation/analytics.py`.
> Status sebelumnya: lihat `docs/code_changes.md` dan `docs/status.md`.

## Ringkasan

Sebelumnya ingestion hanya bisa dijalankan lewat `python main.py` karena seluruh
logikanya berada di dalam blok `if __name__ == "__main__"`. Akibatnya
`pipeline.py` tidak bisa memanggil ingestion tanpa menduplikasi kode.

Sekarang logika ingestion dibungkus menjadi fungsi `run_ingestion()`. `main.py`
dan `pipeline.py` sama-sama memanggil fungsi tersebut, sehingga pipeline bisa
menjalankan alur penuh (`ingestion -> staging -> analytics`) atau hanya
transformasi tanpa network.

## Kondisi sebelum

### `main.py`

`normalize_gdelt()` dan `load_raw()` sudah ada, tetapi alur ingestion masih
inline di blok `__main__`: parsing argumen, extract RSS/GDELT, simpan raw, dan
mencetak ringkasan. Tidak ada fungsi yang bisa diimpor.

```python
if __name__ == "__main__":
    parser = argparse.ArgumentParser(...)
    parser.add_argument("--rss-only", action="store_true")
    args = parser.parse_args()

    conn = get_connection()
    try:
        rss_articles = extract_all_feeds()
        ...
        load_raw(conn, "RSS", None, rss_articles)
        ...
    finally:
        conn.close()
```

### `pipeline.py`

`run_pipeline()` tidak menerima argumen dan mulai dari `get_data(conn)`, jadi
tidak pernah memanggil ingestion. Masih ada import yang tidak dipakai
(`sys`, `Path`, `categorize_articles`, `extract_keyword`) dan `sys.path.append`
yang tidak diperlukan untuk script di root.

```python
def run_pipeline():
    conn = get_connection()
    try:
        raw_articles = get_data(conn)
        ...
```

### `transformation/analytics.py`

`refresh_daily_analytics(conn)` sudah ada, tetapi `get_connection` diimpor tanpa
dipakai dan tidak ada entrypoint untuk menjalankannya sendiri.

## Kondisi sesudah

### `main.py`

Alur ingestion menjadi fungsi reusable. Blok `__main__` hanya menangani CLI dan
koneksi.

```python
def run_ingestion(conn, rss_only=False):
    """Ambil data RSS + GDELT lalu simpan payload mentah ke raw.articles."""
    rss_articles = extract_all_feeds()

    if rss_only:
        gdelt_raw, gdelt_articles = None, []
    else:
        try:
            gdelt_raw = extract_gdelt()
        except RuntimeError as exc:
            gdelt_raw = None
        gdelt_articles = normalize_gdelt(gdelt_raw) if gdelt_raw is not None else []

    load_raw(conn, "RSS", None, rss_articles)
    if gdelt_raw is not None:
        load_raw(conn, "GDELT", GDELT_URL, gdelt_raw)

    print(...)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(...)
    parser.add_argument("--rss-only", action="store_true")
    args = parser.parse_args()

    conn = get_connection()
    try:
        run_ingestion(conn, rss_only=args.rss_only)
    finally:
        conn.close()
```

Perilaku `python main.py` dan `python main.py --rss-only` tidak berubah.

### `pipeline.py`

Menjadi orkestrator dengan ingestion opsional dan flag CLI.

```python
def run_pipeline(rss_only=False, skip_ingestion=False):
    conn = get_connection()
    try:
        if not skip_ingestion:
            run_ingestion(conn, rss_only=rss_only)

        raw_articles = get_data(conn)
        cleaned_articles = clean_data(raw_articles)
        load_cleaned_data(conn, cleaned_articles)
        refresh_daily_analytics(conn)

        print(f"raw rows: {len(raw_articles)} | cleaned: {len(cleaned_articles)}")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
```

Flag yang tersedia:

- `--rss-only` — ingestion RSS saja, GDELT dilewati.
- `--skip-ingestion` — tidak memanggil ingestion; hanya mengolah `raw.articles`
  yang sudah ada (tanpa network).

### `transformation/analytics.py`

Ditambah blok `__main__` agar bisa dijalankan standalone:

```python
if __name__ == "__main__":
    conn = get_connection()
    try:
        refresh_daily_analytics(conn)
        print("analytics.daily_media_summary refreshed")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
```

## Tabel perubahan

| File | Sebelum | Sesudah |
|------|---------|---------|
| `main.py` | Ingestion inline di `__main__` | Fungsi `run_ingestion(conn, rss_only=False)` + CLI tipis |
| `pipeline.py` | `run_pipeline()` tanpa ingestion, ada import mati | `run_pipeline(rss_only, skip_ingestion)` + flag CLI |
| `transformation/analytics.py` | Tanpa entrypoint | Bisa dijalankan standalone |
| `transformation/cleaning.py` | Bug argumen `description` | Memakai `article.get("description")` |
| `requirements.txt` | Tanpa pytest | pytest terpasang (belum ada file test) |

## Dampak perilaku

- `python pipeline.py` sekarang menjalankan alur penuh secara default.
- `python pipeline.py --skip-ingestion` setara dengan perilaku pipeline lama
  (transformasi saja) dan aman dijalankan offline.
- `raw.articles` tetap bertambah setiap ingestion (tidak ada unique constraint),
  tetapi `staging.articles` tetap stabil karena dedup + `ON CONFLICT`.
- `analytics.daily_media_summary` selalu di-refresh penuh (DELETE + INSERT),
  sehingga idempoten.
- Tidak ada perubahan skema database.

## Verifikasi yang sudah dilakukan

```powershell
.\venv\Scripts\python.exe -m py_compile main.py pipeline.py transformation\analytics.py
.\venv\Scripts\python.exe pipeline.py --help
.\venv\Scripts\python.exe pipeline.py --skip-ingestion
```

Hasil:

- `py_compile`: OK.
- `pipeline.py --skip-ingestion`: exit 0, ringkasan `raw rows: 4 | cleaned: 197`.
- Dijalankan berulang: `staging.articles` tetap 197 baris,
  `analytics.daily_media_summary` tetap 21 baris, `sum(total_articles)=197`.
- `transformation\cleaning.py` dan `transformation\analytics.py` standalone: exit 0.

## Step selanjutnya

1. **Tes**: pytest sudah terpasang tetapi belum ada file test. Prioritas:
   `create_content_hash()`, dedup in-memory, `categorize_articles()` fallback
   `"Lainnya"`, `extract_keyword()`, dan `gdelt_date_to_wib()`.
2. **Perbarui dokumentasi status**: `AGENTS.md` dan `docs/status.md` masih
   menyebut bug `description` dan analytics kosong.
3. **Commit** perubahan tanpa `.env`/`venv/`; rotasi password DB yang sudah
   terlanjur masuk git.
4. **Prefect**: bungkus tiap tahap sebagai task setelah pipeline Python stabil.
5. **Dashboard Streamlit** setelah analytics stabil.
6. **README.md + `.env.example`**.
7. **Pindah ke struktur `src/`** (`src/ingestion`, `src/transformation`,
   `src/database`, `src/pipeline.py`).
