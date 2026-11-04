# Media Intelligence & Monitoring Data Pipeline

## 1. Ringkasan Proyek

**Media Intelligence & Monitoring Data Pipeline** adalah proyek data
engineering untuk mengumpulkan, menyimpan, membersihkan, mengategorikan,
dan menyajikan informasi pemberitaan dari beberapa sumber media secara
terstruktur.

Proyek ini dirancang sebagai portofolio yang relevan dengan kegiatan
magang selama enam bulan, khususnya: - Media monitoring dan pemantauan
pemberitaan. - Penyusunan laporan pemberitaan secara berkala. -
Dokumentasi kegiatan dan studi kasus. - Pengarsipan berita berdasarkan
tanggal, sumber, dan kategori.

### Tujuan MVP

Dalam satu hari pengerjaan, targetnya adalah menghasilkan pipeline yang
mampu:

1.  Mengambil metadata berita dari minimal tiga sumber.
2.  Menyimpan data mentah ke PostgreSQL.
3.  Membersihkan dan menyeragamkan data.
4.  Menghapus atau menandai berita duplikat.
5.  Mengategorikan berita menggunakan aturan berbasis kata kunci.
6.  Menyimpan data hasil transformasi ke tabel terkurasi.
7.  Menghasilkan ringkasan jumlah berita.
8.  Menjalankan pipeline melalui Prefect.
9.  Menampilkan hasil monitoring sederhana melalui Streamlit.

> Fokus MVP adalah pipeline yang berjalan dari awal hingga akhir. Fitur
> lanjutan seperti klasifikasi machine learning, scraping situs secara
> mendalam, dan sistem notifikasi dapat dikembangkan setelah versi dasar
> stabil.

------------------------------------------------------------------------

## 2. Keputusan Arsitektur

### Perlukah membuat scraping API sendiri?

**Tidak untuk MVP satu hari.** Gunakan sumber data yang sudah
menyediakan RSS atau API. Kita akan membuat pipeline ingestion sendiri,
bukan membangun layanan scraping API dari nol.

Alasannya: - Lebih cepat diimplementasikan. - RSS dan API lebih
terstruktur daripada mengambil HTML halaman berita. - Mengurangi risiko
perubahan struktur website. - Waktu pengerjaan dapat difokuskan pada
proses data engineering.

### Sumber data

  Sumber          Metode     URL
  --------------- ---------- ---------------------------------------------
  ANTARA          RSS        https://www.antaranews.com/rss/terkini.xml
  CNN Indonesia   RSS        https://www.cnnindonesia.com/rss
  GDELT           REST API   https://api.gdeltproject.org/api/v2/doc/doc

Catatan: - Uji setiap endpoint sebelum membangun keseluruhan pipeline. -
Format dan ketersediaan feed dapat berubah sewaktu-waktu. - Simpan
metadata berita seperti judul, ringkasan, URL, sumber, dan waktu
publikasi. - Jangan menyalin seluruh isi artikel tanpa memastikan izin
dan ketentuan penggunaan sumber. - Patuhi ketentuan penggunaan
masing-masing penyedia data.

### Arsitektur pipeline

``` text
ANTARA RSS ───────┐
CNN Indonesia RSS ├──> Python Ingestion
GDELT API ────────┘          |
                             v
                      PostgreSQL RAW
                             |
                             v
                 Cleaning & Standardization
                             |
                             v
                    Deduplication
                             |
                             v
                    Categorization
                             |
                             v
                    Data Validation
                             |
                             v
                    PostgreSQL STAGING
                             |
                             v
                  PostgreSQL ANALYTICS
                             |
                 ┌───────────┴───────────┐
                 v                       v
          Prefect Monitoring       Streamlit Dashboard
```

### Teknologi yang digunakan

  Komponen             Teknologi        Kegunaan
  -------------------- ---------------- ------------------------------
  Bahasa pemrograman   Python           Implementasi pipeline
  HTTP client          Requests         Mengakses REST API
  RSS parser           Feedparser       Membaca RSS feed
  Data processing      Pandas           Transformasi data
  Database             PostgreSQL       Penyimpanan data
  Database ORM         SQLAlchemy       Koneksi dan operasi database
  Orchestration        Prefect          Mengatur eksekusi pipeline
  Dashboard            Streamlit        Visualisasi hasil
  Version control      Git dan GitHub   Pengelolaan kode

**Belum diperlukan untuk MVP:** Kafka, Spark, Airflow, Kubernetes, atau
microservices. Teknologi tersebut dapat dipertimbangkan jika kebutuhan
skala dan frekuensi pemrosesan meningkat.

------------------------------------------------------------------------

## 3. Desain Database

Gunakan tiga schema untuk memisahkan tahapan data:

-   `raw`: data asli yang diterima dari sumber.
-   `staging`: data yang telah dibersihkan dan diseragamkan.
-   `analytics`: data agregat untuk kebutuhan laporan dan dashboard.

### 3.1 Tabel `raw.articles`

Menyimpan data mentah dari setiap sumber.

  Kolom         Tipe           Keterangan
  ------------- -------------- ---------------------------
  raw_id        BIGSERIAL      Primary key
  source_name   VARCHAR(100)   Nama sumber berita
  source_url    TEXT           Endpoint sumber
  raw_payload   JSONB          Data mentah yang diterima
  ingested_at   TIMESTAMP      Waktu data masuk

### 3.2 Tabel `staging.articles`

Menyimpan data yang telah dibersihkan dan diseragamkan.

  Kolom          Tipe           Keterangan
  -------------- -------------- ------------------------------------
  article_id     BIGSERIAL      Primary key
  source_name    VARCHAR(100)   Nama sumber
  title          TEXT           Judul berita
  description    TEXT           Ringkasan berita
  article_url    TEXT           URL artikel
  published_at   TIMESTAMP      Waktu publikasi
  collected_at   TIMESTAMP      Waktu pengambilan
  category       VARCHAR(100)   Kategori berita
  keywords       TEXT\[\]       Kata kunci yang terdeteksi
  content_hash   VARCHAR(64)    Identitas konten untuk deduplikasi

Tambahkan unique constraint atau mekanisme upsert pada `content_hash`
agar berita yang sama tidak terus dimasukkan sebagai data baru.

### 3.3 Tabel `analytics.daily_media_summary`

Menyimpan ringkasan jumlah berita per tanggal, sumber, dan kategori.

  Kolom            Tipe           Keterangan
  ---------------- -------------- -----------------
  report_date      DATE           Tanggal laporan
  source_name      VARCHAR(100)   Sumber berita
  category         VARCHAR(100)   Kategori berita
  total_articles   INTEGER        Jumlah berita

### 3.4 Tabel opsional `pipeline_runs`

Dapat ditambahkan untuk mencatat eksekusi pipeline.

  Kolom               Tipe          Keterangan
  ------------------- ------------- ---------------------------
  run_id              BIGSERIAL     ID eksekusi
  started_at          TIMESTAMP     Waktu mulai
  finished_at         TIMESTAMP     Waktu selesai
  status              VARCHAR(30)   Success atau failed
  records_extracted   INTEGER       Jumlah data yang diambil
  records_loaded      INTEGER       Jumlah data yang disimpan
  error_message       TEXT          Detail error jika gagal

------------------------------------------------------------------------

## 4. Tahapan Implementasi

## Tahap 1 --- Setup Project dan Environment

**Estimasi: 09.00--10.00**

Buat folder proyek:

``` bash
mkdir media-monitoring-pipeline
cd media-monitoring-pipeline
```

Buat virtual environment:

``` bash
python -m venv venv
```

Aktifkan environment.

Windows:

``` bash
venv\Scripts\activate
```

macOS/Linux:

``` bash
source venv/bin/activate
```

Install dependency:

``` bash
pip install pandas requests feedparser sqlalchemy psycopg2-binary prefect python-dotenv streamlit
```

Simpan dependency:

``` bash
pip freeze > requirements.txt
```

Buat file `.env` untuk konfigurasi database:

``` env
DB_HOST=localhost
DB_PORT=5432
DB_NAME=media_monitoring
DB_USER=postgres
DB_PASSWORD=your_password
```

Jangan commit file `.env` ke GitHub. Buat `.env.example` tanpa password
asli.

**Target tahap 1:** - Project berhasil dibuat. - Virtual environment
aktif. - Semua dependency terpasang. - PostgreSQL tersedia dan dapat
diakses. - Endpoint sumber data berhasil diuji.

## Tahap 2 --- Membuat Ingestion

**Estimasi: 10.00--11.30**

Buat dua jenis extractor:

1.  `rss_extractor.py` untuk ANTARA dan CNN Indonesia.
2.  `gdelt_extractor.py` untuk GDELT API.

Contoh pengambilan RSS:

``` python
import feedparser

def extract_rss(source_name: str, feed_url: str) -> list[dict]:
    feed = feedparser.parse(feed_url)

    articles = []

    for entry in feed.entries:
        articles.append({
            "source_name": source_name,
            "title": entry.get("title"),
            "description": entry.get("summary"),
            "article_url": entry.get("link"),
            "published_at": entry.get("published"),
        })

    return articles
```

Contoh penggunaan:

``` python
antara_articles = extract_rss(
    "ANTARA",
    "https://www.antaranews.com/rss/terkini.xml"
)

cnn_articles = extract_rss(
    "CNN Indonesia",
    "https://www.cnnindonesia.com/rss"
)
```

Untuk GDELT, gunakan endpoint DOC API dengan parameter yang sesuai
dokumentasi resminya. Contoh parameter konseptual:

``` python
params = {
    "query": '("infrastruktur" OR "transportasi" OR "energi")',
    "mode": "artlist",
    "format": "json",
    "maxrecords": 100,
    "timespan": "1d",
}
```

Panggil endpoint menggunakan `requests.get()`, tambahkan timeout,
periksa HTTP status, dan tangani kegagalan koneksi.

**Target tahap 2:** - Ketiga sumber dapat diakses. - Data berita
berhasil diparsing menjadi struktur Python yang seragam. - Error dari
satu sumber tidak menghentikan pengambilan dari sumber lain.

## Tahap 3 --- Membuat Database dan Raw Loading

**Estimasi: 11.30--12.30**

Buat database PostgreSQL:

``` sql
CREATE DATABASE media_monitoring;
```

Buat schema:

``` sql
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS analytics;
```

Buat tabel raw:

``` sql
CREATE TABLE IF NOT EXISTS raw.articles (
    raw_id BIGSERIAL PRIMARY KEY,
    source_name VARCHAR(100) NOT NULL,
    source_url TEXT,
    raw_payload JSONB NOT NULL,
    ingested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

Gunakan SQLAlchemy untuk koneksi dan penyimpanan data. Simpan payload
asli agar data dapat ditelusuri kembali ketika proses transformasi perlu
diperbaiki.

**Target tahap 3:** - Database dan schema berhasil dibuat. - Data mentah
dari sumber berhasil disimpan. - Payload asli tetap tersedia untuk audit
dan debugging.

## Tahap 4 --- Cleaning dan Transformation

**Estimasi: 13.00--14.30**

Lakukan transformasi berikut:

### A. Validasi field wajib

Minimal: - `title` tidak boleh kosong. - `article_url` tidak boleh
kosong. - `source_name` harus diketahui.

Data yang tidak valid jangan langsung dibuang tanpa jejak. Catat jumlah
atau alasan kegagalannya.

### B. Standardisasi

-   Samakan nama kolom.
-   Hilangkan spasi berlebih pada judul dan ringkasan.
-   Ubah format tanggal menjadi tipe datetime yang konsisten.
-   Simpan waktu dalam standar UTC jika memungkinkan.
-   Normalisasi URL secara hati-hati.

### C. Deduplication

Gunakan kombinasi URL yang telah dinormalisasi atau hash dari judul dan
sumber/tanggal sebagai pendekatan awal.

Contoh:

``` python
import hashlib
import re

def create_content_hash(title: str) -> str:
    normalized = re.sub(r"\s+", " ", title.strip().lower())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
```

Hash judul saja dapat menandai dua artikel berbeda dengan judul sama
sebagai duplikat. Untuk versi lebih baik, kombinasikan URL yang
dinormalisasi dan/atau informasi sumber.

### D. Categorization

Gunakan rule-based categorization terlebih dahulu.

Contoh aturan:

  Kategori        Kata kunci contoh
  --------------- ------------------------------------------
  Infrastruktur   jalan, jembatan, pelabuhan, proyek
  Transportasi    kereta, kapal, penerbangan, transportasi
  Energi          listrik, energi, BBM, migas
  Ekonomi         ekonomi, investasi, perdagangan
  Teknologi       digital, teknologi, aplikasi, AI

Contoh implementasi:

``` python
CATEGORY_KEYWORDS = {
    "Infrastruktur": ["jalan", "jembatan", "pelabuhan", "proyek"],
    "Transportasi": ["kereta", "kapal", "penerbangan", "transportasi"],
    "Energi": ["listrik", "energi", "bbm", "migas"],
    "Ekonomi": ["ekonomi", "investasi", "perdagangan"],
    "Teknologi": ["digital", "teknologi", "aplikasi", "ai"],
}

def categorize_article(title: str, description: str = "") -> str:
    text = f"{title} {description}".lower()

    for category, keywords in CATEGORY_KEYWORDS.items():
        if any(keyword in text for keyword in keywords):
            return category

    return "Lainnya"
```

> Klasifikasi ini berbasis aturan kata kunci, bukan machine learning.
> Satu berita juga mungkin relevan terhadap lebih dari satu kategori.
> Untuk MVP, gunakan satu kategori utama terlebih dahulu.

### E. Data quality checks

Periksa: - Jumlah data masuk. - Jumlah data valid. - Jumlah data
duplikat. - Jumlah data tanpa tanggal publikasi. - Jumlah data per
sumber. - Jumlah data per kategori.

**Target tahap 4:** - Data memiliki format yang konsisten. - Data tidak
valid teridentifikasi. - Duplikasi terdeteksi. - Kategori berita
terbentuk. - Hasil transformasi siap dimuat ke staging.

## Tahap 5 --- Load Staging dan Analytics

**Estimasi: 14.30--15.30**

Buat tabel staging:

``` sql
CREATE TABLE IF NOT EXISTS staging.articles (
    article_id BIGSERIAL PRIMARY KEY,
    source_name VARCHAR(100) NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    article_url TEXT NOT NULL,
    published_at TIMESTAMP,
    collected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    category VARCHAR(100),
    keywords TEXT[],
    content_hash VARCHAR(64) UNIQUE
);
```

Masukkan hasil transformasi menggunakan mekanisme upsert agar data yang
sudah pernah diproses tidak dimasukkan berulang kali.

Buat tabel ringkasan:

``` sql
CREATE TABLE IF NOT EXISTS analytics.daily_media_summary (
    report_date DATE NOT NULL,
    source_name VARCHAR(100) NOT NULL,
    category VARCHAR(100) NOT NULL,
    total_articles INTEGER NOT NULL,
    PRIMARY KEY (report_date, source_name, category)
);
```

Contoh query agregasi:

``` sql
SELECT
    DATE(published_at) AS report_date,
    source_name,
    category,
    COUNT(*) AS total_articles
FROM staging.articles
GROUP BY
    DATE(published_at),
    source_name,
    category;
```

**Target tahap 5:** - Data bersih masuk ke staging. - Data agregat
tersedia di analytics. - Data dapat ditelusuri berdasarkan sumber,
tanggal, dan kategori.

## Tahap 6 --- Orchestration dengan Prefect

**Estimasi: 15.30--16.30**

Susun pipeline menjadi beberapa task:

``` text
extract_sources
      |
      v
load_raw_data
      |
      v
clean_and_standardize
      |
      v
deduplicate_articles
      |
      v
categorize_articles
      |
      v
validate_data
      |
      v
load_staging
      |
      v
refresh_analytics
```

Gunakan Prefect untuk: - Mengatur urutan task. - Mencatat status
eksekusi. - Menyimpan log. - Mengatur retry pada task yang gagal. -
Menjalankan pipeline secara berkala.

Untuk MVP, jalankan secara manual terlebih dahulu. Setelah berhasil,
atur jadwal berkala, misalnya setiap 30--60 menit. Pastikan proses
upsert dan deduplikasi aman jika pipeline dijalankan berulang kali.

**Target tahap 6:** - Seluruh pipeline dapat dijalankan melalui satu
Prefect flow. - Status dan error dapat dipantau. - Kegagalan pada proses
tertentu dapat ditelusuri.

## Tahap 7 --- Dashboard dan Dokumentasi

**Estimasi: 16.30--17.30**

Buat dashboard Streamlit dengan komponen berikut:

### KPI utama

-   Total berita terkumpul.
-   Total sumber berita.
-   Total kategori.
-   Jumlah berita hari ini.

### Visualisasi

-   Tren jumlah berita per hari.
-   Distribusi berita berdasarkan sumber.
-   Distribusi berita berdasarkan kategori.
-   Tabel berita terbaru.
-   Filter tanggal, sumber, dan kategori.

### Dokumentasi

Siapkan: - README.md. - Architecture diagram. - Data dictionary. -
Penjelasan data quality. - Cara instalasi dan menjalankan pipeline. -
Screenshot dashboard. - Contoh hasil eksekusi pipeline.

**Target tahap 7:** - Dashboard dapat membaca data PostgreSQL. -
Pengguna dapat melihat ringkasan dan daftar berita. - Repository
memiliki dokumentasi yang dapat diikuti.

------------------------------------------------------------------------

## 5. Struktur Repository

``` text
media-monitoring-pipeline/
│
├── src/
│   ├── ingestion/
│   │   ├── rss_extractor.py
│   │   └── gdelt_extractor.py
│   │
│   ├── transformation/
│   │   ├── cleaning.py
│   │   ├── deduplication.py
│   │   └── categorization.py
│   │
│   ├── database/
│   │   ├── connection.py
│   │   └── loader.py
│   │
│   └── pipeline.py
│
├── flows/
│   └── media_monitoring_flow.py
│
├── sql/
│   ├── create_schema.sql
│   └── create_tables.sql
│
├── dashboard/
│   └── app.py
│
├── docs/
│   ├── architecture.md
│   ├── data_dictionary.md
│   └── data_quality.md
│
├── tests/
│   └── test_transformation.py
│
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

Struktur ini dapat disederhanakan jika waktu satu hari tidak mencukupi.
Prioritaskan modul ingestion, transformation, database, dan pipeline
terlebih dahulu.

------------------------------------------------------------------------

## 6. Timeline Pengerjaan Satu Hari

  -----------------------------------------------------------------------
  Waktu                   Aktivitas               Output
  ----------------------- ----------------------- -----------------------
  09.00--10.00            Setup environment dan   Environment siap,
                          uji sumber              endpoint teruji

  10.00--11.30            Implementasi ingestion  Extractor RSS dan API

  11.30--12.30            Setup PostgreSQL dan    Raw data tersimpan
                          raw table               

  12.30--13.00            Istirahat               ---

  13.00--14.30            Cleaning,               Data terstandardisasi
                          deduplication,          
                          categorization          

  14.30--15.30            Load staging dan        Tabel terkurasi dan
                          analytics               agregat

  15.30--16.30            Integrasi Prefect       Pipeline terorkestrasi

  16.30--17.30            Dashboard dan           Dashboard MVP dan
                          dokumentasi             README
  -----------------------------------------------------------------------

### Prioritas jika waktu mulai terbatas

Urutan prioritas yang harus dipertahankan:

1.  Ingestion minimal dua RSS/API yang berhasil.
2.  Penyimpanan raw ke PostgreSQL.
3.  Cleaning dan deduplication.
4.  Penyimpanan data staging.
5.  Satu query ringkasan analytics.
6.  Prefect flow.
7.  Dashboard Streamlit.

Lebih baik memiliki pipeline sederhana yang benar-benar berjalan
daripada banyak komponen yang belum terintegrasi.

------------------------------------------------------------------------

## 7. Definition of Done

MVP dianggap selesai jika:

-   [ ] Minimal tiga sumber data telah diuji; minimal dua sumber
    berhasil diintegrasikan.
-   [ ] Data mentah tersimpan di PostgreSQL.
-   [ ] Data hasil transformasi tersimpan di staging.
-   [ ] Field penting telah divalidasi.
-   [ ] Duplikasi dapat dideteksi.
-   [ ] Kategori berita terbentuk.
-   [ ] Ringkasan jumlah berita dapat dihasilkan melalui SQL.
-   [ ] Pipeline dapat dijalankan melalui Prefect.
-   [ ] Error dan status eksekusi dapat ditelusuri.
-   [ ] Dashboard dapat menampilkan data dari database.
-   [ ] README dan dokumentasi teknis tersedia.

------------------------------------------------------------------------

## 8. Pengembangan Setelah MVP

Setelah pipeline dasar berjalan, fitur berikut dapat ditambahkan secara
bertahap:

1.  **Sentiment analysis:** mengidentifikasi kecenderungan sentimen
    pemberitaan.
2.  **Entity extraction:** mendeteksi nama perusahaan, organisasi,
    lokasi, dan tokoh.
3.  **Multi-label classification:** satu berita dapat masuk ke beberapa
    kategori.
4.  **Alert system:** mengirim notifikasi Telegram ketika kata kunci
    atau topik tertentu muncul.
5.  **Search and archive:** pencarian berita berdasarkan kata kunci,
    tanggal, dan sumber.
6.  **Automated reporting:** membuat laporan harian atau mingguan secara
    otomatis.
7.  **Monitoring reliability:** memantau kegagalan sumber, keterlambatan
    data, dan kualitas pipeline.

Jangan mengimplementasikan semua fitur tersebut pada hari pertama.
Pastikan aliran data utama stabil lebih dahulu.

------------------------------------------------------------------------

## 9. Referensi Teknis

-   ANTARA RSS: https://www.antaranews.com/rss/
-   CNN Indonesia RSS: https://www.cnnindonesia.com/rss
-   GDELT DOC API: https://api.gdeltproject.org/api/v2/doc/doc
-   GDELT DOC API documentation:
    https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/
-   Feedparser documentation: https://feedparser.readthedocs.io/
-   Requests documentation: https://requests.readthedocs.io/
-   SQLAlchemy documentation: https://docs.sqlalchemy.org/
-   Prefect documentation: https://docs.prefect.io/
-   Streamlit documentation: https://docs.streamlit.io/

------------------------------------------------------------------------

## 10. Langkah Pertama yang Harus Dikerjakan

Mulai dari **Tahap 1: Setup Project dan Environment**.

Jangan langsung membuat dashboard atau mengimplementasikan seluruh flow.
Pastikan terlebih dahulu: 1. Python environment berjalan. 2. PostgreSQL
dapat diakses. 3. ANTARA RSS dapat dibaca. 4. CNN Indonesia RSS dapat
dibaca. 5. GDELT API dapat mengembalikan respons yang valid.

Setelah lima hal tersebut berhasil, lanjutkan ke implementasi ingestion
dan penyimpanan raw data.
