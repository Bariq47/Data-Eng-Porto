from conf import get_connection 

# cleaning data dari raw.articles

def get_data(conn):
    # Ambil data mentah dari raw.articles
    with conn.cursor() as cur:
        cur.execute("SELECT raw_payload FROM raw.articles")
        articles = cur.fetchall()
    return articles

def clean_data(articles):
    cleaned_articles = []
    for row in articles:
    
        raw_payload = row[0] #Ambil row dari hasil fetchall (tuple)
        if not isinstance(raw_payload, list):
            continue  
        
        for article in raw_payload:

            if not isinstance(article, dict):
                continue

            # Null Guard: title & article_url wajib (NOT NULL di DB)
            article_url = article.get("url")
            title = article.get("title")

            if not article_url or not title:
                continue
            cleaned_articles.append({
                "source_name": article.get("source_name"),
                "title": article.get("title"),
                "description": article.get("description"),
                "article_url": article.get("url"),
                "published_at": article.get("seendate"),
            })
    return cleaned_articles

def load_cleaned_data(conn, cleaned_articles):
    with conn.cursor() as cur:
        for article in cleaned_articles:
            cur.execute(
                """INSERT INTO staging.articles (source_name, title, description, article_url, published_at)
                   VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (article_url) DO NOTHING
                   """,
                (
                    article["source_name"],
                    article["title"],
                    article["description"],
                    article["article_url"],
                    article["published_at"]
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