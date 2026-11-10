import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))  # Tambahkan parent directory

from conf import get_connection 

def refresh_daily_analytics(conn):
    with conn.cursor() as cur:
        cur.execute("DELETE FROM analytics.daily_media_summary")
        cur.execute("""
        INSERT INTO analytics.daily_media_summary
            (report_date, source_name, category, total_articles)        
        SELECT published_at::date,
                source_name,
                category,
                count(*)
        FROM staging.articles
        WHERE published_at IS NOT NULL
        GROUP BY 1,2,3
 """)
    conn.commit()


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