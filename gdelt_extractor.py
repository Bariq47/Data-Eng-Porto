from datetime import datetime, timezone, timedelta
import time
import requests

URL = "https://api.gdeltproject.org/api/v2/doc/doc"

# GDELT meminta klien teridentifikasi; tanpa User-Agent pun tetap jalan,
# tapi dengan UA yang jelas rate limit lebih bersahabat.
HEADERS = {
    "User-Agent": (
        "DataEngPorto/1.0 (media-monitoring portfolio project; "
        "python-requests)"
    ),
}

PARAMS = {
    "query": '("PAL Indonesia" OR "PT PAL")',
    "mode": "artlist",
    "format": "json",
    "maxrecords": 200,
    "timespan": "7d",  # GDELT hanya mendukung lowercase; maksimal 3 bulan ke belakang
}

_WIB = timezone(timedelta(hours=7))  # UTC+7

def gdelt_date_to_wib(seendate):
    if not seendate:
        return None
    dt_utc = datetime.strptime(seendate, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    return dt_utc.astimezone(_WIB).strftime("%Y-%m-%d %H:%M:%S")

def extract_gdelt(params=PARAMS, retries=4, timeout=30):
    for attempt in range(1, retries + 1):
        response = requests.get(URL, params=params, timeout=timeout, headers=HEADERS)

        if response.status_code == 200:
            try:
                data = response.json()
            except ValueError:
                raise RuntimeError(
                    f"GDELT: respons bukan JSON -> {response.text[:200]}"
                )
            return data.get("articles", [])

        if response.status_code == 429:
            print(f"[gdelt] rate limit (429), percobaan {attempt}/{retries}")
            if attempt == retries:
                break
            # GDELT DOC API: batas 1 request / 15 detik per IP, dan saat
            # sibuk bisa 429 beruntun. Backoff eksponensial mulai di 30s
            # (melewati jendela 15 detik) lalu 60s, 120s. Total worst-case
            # ~210s — wajar untuk satu-satunya sumber fetch GDELT.
            wait = 30 * (2 ** (attempt - 1))
            print(f"[gdelt] tunggu {wait}s sebelum coba lagi")
            time.sleep(wait)
            continue

        response.raise_for_status()

    raise RuntimeError("GDELT: gagal setelah retry (rate limit terus-menerus)")


if __name__ == "__main__":
    articles = extract_gdelt()
    print(f"Total artikel: {len(articles)}")
    for article in articles[:5]:
        print("-", article.get("title"), "|", article.get("seendate"))
