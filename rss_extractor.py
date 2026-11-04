from datetime import datetime, timezone, timedelta
import feedparser
import re
import requests

FEEDS = {
    "ANTARA": "https://www.antaranews.com/rss/terkini.xml",
    "CNN Indonesia": "https://www.cnnindonesia.com/rss",
}

# Wajib: CNN Indonesia memblokir User-Agent default python-requests dengan 403.
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/xml, text/xml, */*",
}

_HTML_TAG = re.compile(r"<[^>]+>")
_WIB = timezone(timedelta(hours=7))  # UTC+7

def _clean(text): #Buang tag HTML dan rapikan spasi berlebih dari description RSS.
    if not text:
        return None
    return re.sub(r"\s+", " ", _HTML_TAG.sub("", text)).strip()

def _parse_pubdate(entry):
    parsed = entry.get('published_parsed')
    if not parsed:
        return None
    dt_utc = datetime(*parsed[:6], tzinfo=timezone.utc)
    return dt_utc.astimezone(_WIB).strftime("%Y-%m-%d %H:%M:%S")

def extract_rss(source_name, feed_url, timeout=30):
    response = requests.get(feed_url, timeout=timeout, headers=HEADERS)
    response.raise_for_status()

    feed = feedparser.parse(response.content)
    articles = []

    for entry in feed.entries:
        title = entry.get("title")
        link = entry.get("link")
        if not title or not link:
            continue
        articles.append({
            "source_name": source_name,
            "title": title,
            "description": _clean(entry.get("description")),
            "article_url": link,
            "published_at": _parse_pubdate(entry),
        })
    return articles

def extract_all_feeds(feeds=FEEDS):
    all_articles = []
    for source_name, feed_url in feeds.items():
        try:
            all_articles.extend(extract_rss(source_name, feed_url))
        except Exception as exc:  # noqa: BLE001 - lanjutkan sumber lain
            print(f"[rss] gagal ambil {source_name}: {exc}")
    return all_articles