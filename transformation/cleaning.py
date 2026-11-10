import sys
import hashlib
import re
import unicodedata
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))  # Tambahkan parent directory

from transformation.categorization import categorize_articles, extract_keyword
from conf import get_connection 
from gdelt_extractor import gdelt_date_to_wib
_WS = re.compile(r"\s+")

def _normalize(text):
    text = unicodedata.normalize("NFKC", text or "")
    return _WS.sub(" ", text.strip().lower())

def create_content_hash(title, article_url,):
    normalized = f"{_normalize(title)}|{_normalize(article_url)}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

# cleaning data dari raw.articles
def get_data(conn):
    # Ambil data mentah dari raw.articles
    with conn.cursor() as cur:
        cur.execute("SELECT raw_payload FROM raw.articles")
        articles = cur.fetchall()
    return articles

def clean_data(articles):
    cleaned_articles = []
    seen_hashes = set()  # Untuk mendeteksi duplikat

    for row in articles:
        raw_payload = row[0] #Ambil row dari hasil fetchall (tuple)
        if not isinstance(raw_payload, list):
            continue  
        
        for article in raw_payload:
            if not isinstance(article, dict):
                continue

            # Null Guard: title & article_url wajib (NOT NULL di DB)
            title = (article.get("title") or "").strip()
            article_url = article.get("article_url") or article.get("url") 

            if not article_url or not title:
                continue

            content_hash = create_content_hash(title, article_url)
            if content_hash in seen_hashes:
                continue 
            seen_hashes.add(content_hash)

            published_at = article.get("published_at")
            if not published_at and article.get("seendate"):
                published_at = gdelt_date_to_wib(article.get("seendate"))

            source_name = article.get("source_name") or "GDELT"

            cleaned_articles.append({
                "source_name": source_name,
                "title": title,
                "description": article.get("description"),
                "article_url": article_url,
                "published_at": published_at,
                "category": categorize_articles(title, article.get("description")),
                "keywords": extract_keyword(title, article.get("description")),
                "content_hash": content_hash
            })
    return cleaned_articles

def load_cleaned_data(conn, cleaned_articles):
    with conn.cursor() as cur:
        for article in cleaned_articles:
            cur.execute(
                """INSERT INTO staging.articles (source_name, title, description, article_url, published_at, category, keywords, content_hash)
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
                )
            )
    conn.commit()



if __name__ == "__main__":
    conn = get_connection()
    try:
        articles = get_data(conn)
        cleaned_articles = clean_data(articles)
        load_cleaned_data(conn, cleaned_articles)

        print(f"Total data raw: {len(articles)}")
        print(f"Total data cleaned: {len(cleaned_articles)}")

    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# struktur staging.articles = source_name, title, description, article_url, published_at
# def load_raw(conn, source_name, source_url, payload):
#     """Simpan payload mentah (list/dict) ke raw.articles sebagai JSONB."""
#     with conn.cursor() as cur:
#         cur.execute(
#             """INSERT INTO raw.articles (source_name, source_url, raw_payload)
#                VALUES (%s, %s, %s)""",
#             (source_name, source_url, Json(payload)),
#         )
#     conn.commit()