import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parent.parent))  # Tambahkan parent directory

CATEGORY_KEYWORDS = {
    "Politik": ["politik", "pemilu", "pemerintah", "parlemen", "partai"],
    "Ekonomi": ["ekonomi", "bisnis", "keuangan", "investasi", "pasar"],
    "Teknologi": ["teknologi", "inovasi", "digital", "software", "hardware"],
    "Olahraga": ["olahraga", "sepak bola", "basket", "tenis", "atlet"],
    "Kesehatan": ["kesehatan", "medis", "rumah sakit", "dokter", "penyakit"],
    "Pendidikan": ["pendidikan", "sekolah", "universitas", "guru", "siswa"],
    "Hiburan": ["hiburan", "film", "musik", "selebriti", "acara"],
    "Lingkungan": ["lingkungan", "alam", "polusi", "konservasi", "bencana"],
    "Kriminal": ["kriminalitas", "kejahatan", "polisi", "penjara", "kasus"],
    "Internasional": ["internasional", "dunia", "negara lain"]
}

def categorize_articles(title, description):
    # return kategori dengan skor keyword tertinggi or lainnya:
    
    text = f"{title} {description or ''}".lower()
    scores = {
        category: sum(keyword in text for keyword in keywords)
        for category, keywords in CATEGORY_KEYWORDS.items()
    }
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "Lainnya"

def extract_keyword(title, description):
    # kumpulkan semua keyword yang cocok dalam kolom TEXT[]
    text = f"{title} {description or ''}".lower()
    return sorted(
        {
            keyword
            for keywords in CATEGORY_KEYWORDS.values()
            for keyword in keywords
            if keyword in text
        }
    )
