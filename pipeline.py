import argparse

from conf import get_connection
from main import run_ingestion
from transformation.cleaning import get_data, clean_data, load_cleaned_data
from transformation.analytics import refresh_daily_analytics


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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Pipeline: ingestion -> staging -> analytics"
    )
    parser.add_argument(
        "--rss-only",
        action="store_true",
        help="Lewati GDELT saat ingestion.",
    )
    parser.add_argument(
        "--skip-ingestion",
        action="store_true",
        help="Hanya olah raw.articles yang sudah ada (tanpa network).",
    )
    args = parser.parse_args()

    run_pipeline(rss_only=args.rss_only, skip_ingestion=args.skip_ingestion)
