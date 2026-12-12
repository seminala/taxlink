"""TaxLink — konfigurasi model dan parameter pipeline (Tabel 11 BAB III).

API key dibaca dari environment variable / berkas .env dan tidak ditulis di kode.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=True)  # .env proyek diutamakan di atas variabel sistem

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "gemini-embedding-001")

# ---------------------------------------------------------------- lokasi berkas
DATA_DIR = BASE_DIR / "data"

# basis pengetahuan (dibangun oleh ingest.py)
KNOWLEDGE_DIR = DATA_DIR / "knowledge"
SOURCES_FILE = KNOWLEDGE_DIR / "sources.json"          # daftar 41 halaman (Tabel 2)
RAW_DIR = KNOWLEDGE_DIR / "raw"                         # salinan HTML hasil scraping
DOCS_FILE = KNOWLEDGE_DIR / "tax_docs.json"             # dokumen bersih (skema Tabel 3)
CHUNKS_FILE = KNOWLEDGE_DIR / "chunks.json"             # chunk yang di-embed
SCRAPE_REPORT_FILE = KNOWLEDGE_DIR / "scrape_report.json"
CHROMA_DIR = BASE_DIR / "chroma_db"                     # vector database persisten
COLLECTION = "coretaxpedia"

# evaluasi (dikelola oleh golden.py, dipakai evaluate.py)
EVALUATION_DIR = DATA_DIR / "evaluation"
GOLDEN_FILE = EVALUATION_DIR / "golden_dataset.json"    # data uji akhir
DEV_FILE = EVALUATION_DIR / "dev_questions.json"        # data penyetelan
VALIDATION_SHEET = EVALUATION_DIR / "lembar_validasi_golden.xlsx"

# kamus istilah (dibaca glossary.py dan antarmuka)
GLOSSARY_FILE = BASE_DIR / "static" / "data" / "istilah.json"

# Chunking: halaman <= 2.000 karakter utuh; lebih panjang dipecah 1.500/200
CHUNK_WHOLE_MAX = 2000
CHUNK_SIZE = 1500
CHUNK_OVERLAP = 200

# Embedding
EMBEDDING_DIM = 768

# Retrieval
TOP_K = 4
SIMILARITY_THRESHOLD = float(os.getenv("SIMILARITY_THRESHOLD", "0.70"))  # nilai awal, dikalibrasi Sprint 3/5

# Generasi
THINKING_LEVEL = "low"
MAX_OUTPUT_TOKENS = 1024

HTTP_TIMEOUT_MS = 30_000
GENERATE_RETRIES = 1  # percobaan ulang saat layanan model sibuk (429/5xx)

DJP_CHANNELS ="pajak.go.id, Kring Pajak 1500200, atau Kantor Pelayanan Pajak (KPP) terdekat"


def require_api_key() -> str:
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY belum diisi. Salin .env.example menjadi .env lalu isi API key.")
    return GEMINI_API_KEY
