from psycopg2.extras import Json

import argparse

from rss_extractor import extract_all_feeds
from gdelt_extractor import extract_gdelt, gdelt_date_to_wib, URL as GDELT_URL
from conf import get_connection


# Normalize gdelt articles to match the RSS article structure
def normalize_gdelt(articles):
    normalized = []
    for article in articles:
        # Null Guard: title & article_url wajib (NOT NULL di DB)
        article_url = article.get("url")
        title = article.get("title")
        if not article_url or not title:
            continue
        normalized.append({
            "source_name": "GDELT",
            "title": title,
            "description": None,  # GDELT API tidak menyediakan deskripsi
            "article_url": article_url,
            "published_at": gdelt_date_to_wib(article.get("seendate")),
        })
    return normalized


def load_raw(conn, source_name, source_url, payload):
    """Simpan payload mentah (list/dict) ke raw.articles sebagai JSONB."""
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO raw.articles (source_name, source_url, raw_payload)
               VALUES (%s, %s, %s)""",
            (source_name, source_url, Json(payload)),
        )
    conn.commit()


def run_ingestion(conn, rss_only=False):
    """Ambil data RSS + GDELT lalu simpan payload mentah ke raw.articles."""
    rss_articles = extract_all_feeds()

    if rss_only:
        gdelt_raw, gdelt_articles = None, []
        print("[main] mode --rss-only: GDELT tidak dipanggil.")
    else:
        # GDELT boleh gagal (rate limit 429) tanpa menggagalkan seluruh
        # pipeline — RSS sudah dapat disimpan dulu.
        try:
            gdelt_raw = extract_gdelt()
        except RuntimeError as exc:
            print(f"[gdelt] dilewati: {exc}")
            gdelt_raw = None
        gdelt_articles = normalize_gdelt(gdelt_raw) if gdelt_raw is not None else []

    # Simpan payload MENTAH per sumber (prinsip raw = data asli untuk audit).
    load_raw(conn, "RSS", None, rss_articles)
    if gdelt_raw is not None:
        load_raw(conn, "GDELT", GDELT_URL, gdelt_raw)

    print(f"RSS: {len(rss_articles)} | GDELT: {len(gdelt_articles)} "
          f"| total seragam: {len(rss_articles) + len(gdelt_articles)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ingestion pipeline: RSS + GDELT -> raw.articles")
    parser.add_argument(
        "--rss-only",
        action="store_true",
        help="Lewati GDELT (berguna memverifikasi RSS/DB saat GDELT 429).",
    )
    args = parser.parse_args()

    conn = get_connection()
    try:
        run_ingestion(conn, rss_only=args.rss_only)
    finally:
        conn.close()
