"""TaxLink — pengumpulan dan pembersihan dokumen basis pengetahuan.

Tahap ini mengambil halaman Coretaxpedia yang terdaftar di data/knowledge/sources.json,
membersihkan teksnya, lalu menyimpannya ke data/knowledge/tax_docs.json dengan skema
Tabel 3 BAB III (doc_id, title, topic, text, url, updated_at, accessed_at, source).

Perintah `index` memecah dokumen menjadi chunk, membuat embedding dengan
gemini-embedding-001, lalu menyimpannya ke ChromaDB (./chroma_db).

Penggunaan:
    .venv\\Scripts\\python ingest.py scrape               # unduh ulang semua halaman
    .venv\\Scripts\\python ingest.py scrape --from-cache  # olah ulang dari HTML tersimpan
    .venv\\Scripts\\python ingest.py scrape --only data-unit-keluarga
    .venv\\Scripts\\python ingest.py revise               # terapkan revisi validasi pakar ke tax_docs.json
    .venv\\Scripts\\python ingest.py index                # chunking + embedding + ChromaDB

Revisi teks berdasarkan validasi petugas pajak dicatat di data/knowledge/revisi_validasi.json dan
diterapkan otomatis sesudah scrape, sehingga tidak hilang bila halaman diambil ulang.
"""
import argparse
import json
import re
import sys
import time
from datetime import date, datetime
from urllib import robotparser

import requests
from bs4 import BeautifulSoup, Comment, NavigableString, Tag

import config
from config import BASE_DIR, CHUNKS_FILE, DOCS_FILE, KNOWLEDGE_DIR, RAW_DIR, SOURCES_FILE
from config import SCRAPE_REPORT_FILE as REPORT_FILE

PARTIAL_URL = "https://pajak.go.id/coretaxpedia/faq/partial/{slug}"
ROBOTS_URL = "https://pajak.go.id/robots.txt"
USER_AGENT = "TaxLink-research/0.1 (penelitian skripsi; scraping terbatas 41 halaman)"
DELAY_SECONDS = 1.0
SOURCE_NAME = "Coretaxpedia DJP"

MONTHS = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Mei": 5, "Jun": 6, "Jul": 7,
          "Aug": 8, "Agu": 8, "Sep": 9, "Oct": 10, "Okt": 10, "Nov": 11, "Dec": 12, "Des": 12}

# Bagian yang tidak memuat informasi substantif (BAB III, Proses Pengumpulan Dokumen).
STOP_HEADINGS = re.compile(r"^(artikel terkait|baca juga)\s*:?$", re.I)
NOISE_SENTENCE = re.compile(r"video tutorial|saksikan video|artikel terkait", re.I)
BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre"}


# ---------------------------------------------------------------- pengambilan
def check_robots() -> None:
    rp = robotparser.RobotFileParser(ROBOTS_URL)
    rp.read()
    sample = PARTIAL_URL.format(slug="contoh")
    if not rp.can_fetch(USER_AGENT, sample):
        sys.exit(f"robots.txt tidak mengizinkan akses ke {sample}; scraping dihentikan.")


def fetch(session: requests.Session, slug: str, retries: int = 2) -> str:
    url = PARTIAL_URL.format(slug=slug)
    for attempt in range(retries + 1):
        try:
            resp = session.get(url, timeout=30)
            resp.raise_for_status()
            return resp.text
        except requests.RequestException as exc:
            if attempt == retries:
                raise
            wait = DELAY_SECONDS * (attempt + 2)
            print(f"  ! {slug}: {exc} — mencoba lagi dalam {wait:.0f} detik")
            time.sleep(wait)
    raise RuntimeError("tidak tercapai")


# ---------------------------------------------------------------- pembersihan
def _norm(text: str) -> str:
    text = text.replace("\xa0", " ").replace("​", "")
    text = re.sub(r"[ \t]+", " ", text).strip()
    text = re.sub(r"\s+([.,;:!?)])", r"\1", text)   # spasi sebelum tanda baca
    text = re.sub(r"([(“])\s+", r"\1", text)   # hanya pembuka; tanda kutip lurus bisa penutup
    return text


def _inline_text(el: Tag, skip: tuple[str, ...] = ()) -> list[str]:
    """Teks satu elemen blok; <br> menjadi baris baru, daftar bersarang dilewati."""
    parts: list[str] = []
    for node in el.descendants:
        if isinstance(node, Tag) and node.name == "br":
            parts.append("\n")
        elif isinstance(node, NavigableString) and not isinstance(node, Comment):
            parent = node.parent
            while parent is not None and parent is not el:
                if parent.name in skip or parent.name in ("script", "style"):
                    break
                parent = parent.parent
            else:
                parts.append(str(node))
    return [ln for ln in (_norm(x) for x in "".join(parts).split("\n")) if ln]


def _walk(node: Tag, lines: list[str], stats: dict, indent: str = "") -> None:
    for child in node.children:
        if isinstance(child, NavigableString):
            text = _norm(str(child))
            if text:
                lines.append(indent + text)
            continue
        if not isinstance(child, Tag) or child.name in ("script", "style"):
            continue
        name = child.name
        if name in ("ul", "ol"):
            items = child.find_all("li", recursive=False)
            for i, li in enumerate(items, 1):
                marker = f"{i}. " if name == "ol" else "- "
                text = " ".join(_inline_text(li, skip=("ul", "ol")))
                if text:
                    lines.append(f"{indent}{marker}{text}")
                for sub in li.find_all(["ul", "ol"], recursive=False):
                    _walk(BeautifulSoup(str(sub), "html.parser"), lines, stats, indent + "   ")
        elif name == "table" or (name == "figure" and child.find("table")):
            table = child if name == "table" else child.find("table")
            for tr in table.find_all("tr"):
                cells = [" ".join(_inline_text(td)) for td in tr.find_all(["td", "th"])]
                if any(cells):
                    lines.append(indent + " | ".join(cells))
        elif name == "figure" or name == "img":
            if child.find("img") or name == "img":
                stats["images_skipped"] += 1
            if child.find("iframe") or child.find("oembed"):
                stats["videos_skipped"] += 1
        elif name in ("iframe", "oembed", "video"):
            stats["videos_skipped"] += 1
        elif name in BLOCK_TAGS:
            stats["images_skipped"] += len(child.find_all("img"))
            lines.extend(indent + ln for ln in _inline_text(child))
        else:  # div, section, span di tingkat atas, dll.
            _walk(child, lines, stats, indent)


def clean_lines(lines: list[str]) -> list[str]:
    out: list[str] = []
    for line in lines:
        if STOP_HEADINGS.match(line.strip(" -")):
            break  # daftar artikel terkait selalu berada di akhir halaman
        if NOISE_SENTENCE.search(line):
            sentences = re.split(r"(?<=[.!?])\s+", line)
            line = " ".join(s for s in sentences if not NOISE_SENTENCE.search(s)).strip()
            if re.fullmatch(r"(\d+\.|-)?", line):
                continue
        if not re.search(r"[0-9A-Za-zÀ-ÿ]", line):
            continue  # hanya simbol, mis. "⚠"
        out.append(line)
    return out


def parse_date(text: str) -> str | None:
    m = re.search(r"(\d{1,2})\s+([A-Za-z]{3})\w*\s+(\d{4})", text)
    if not m or m.group(2)[:3].title() not in MONTHS:
        return None
    return date(int(m.group(3)), MONTHS[m.group(2)[:3].title()], int(m.group(1))).isoformat()


def parse_page(html: str) -> tuple[dict, dict]:
    soup = BeautifulSoup(html, "html.parser")
    h2 = soup.find("h2")
    updated = None
    for p in soup.find_all("p"):
        if "Terakhir diupdate" in p.get_text():
            updated = parse_date(p.get_text(" ", strip=True))
            break
    content = soup.select_one(".faq-answer-content")
    stats = {"images_skipped": 0, "videos_skipped": 0}
    lines: list[str] = []
    if content is not None:
        _walk(content, lines, stats)
    text = "\n".join(clean_lines(lines))
    return {"title": _norm(h2.get_text(" ")) if h2 else "", "updated_at": updated, "text": text}, stats


# ---------------------------------------------------------------- perintah
def cmd_scrape(args: argparse.Namespace) -> None:
    sources = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
    docs_meta = sources["dokumen"]
    if args.only:
        docs_meta = [d for d in docs_meta if d["slug"] in set(args.only)]
        if not docs_meta:
            sys.exit("Slug tidak ditemukan di data/knowledge/sources.json.")
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    existing = {}
    if DOCS_FILE.exists():
        existing = {d["doc_id"]: d for d in json.loads(DOCS_FILE.read_text(encoding="utf-8"))}

    session = None
    if not args.from_cache:
        check_robots()
        session = requests.Session()
        session.headers["User-Agent"] = USER_AGENT

    today = date.today().isoformat()
    report = []
    for i, meta in enumerate(docs_meta, 1):
        slug = meta["slug"]
        raw_path = RAW_DIR / f"{slug}.html"
        if args.from_cache:
            if not raw_path.exists():
                print(f"[{i:02d}/{len(docs_meta)}] {slug}: HTML tersimpan tidak ada, dilewati")
                continue
            html = raw_path.read_text(encoding="utf-8")
            accessed = existing.get(slug, {}).get("accessed_at") or datetime.fromtimestamp(raw_path.stat().st_mtime).date().isoformat()
        else:
            if i > 1:
                time.sleep(DELAY_SECONDS)
            html = fetch(session, slug)
            raw_path.write_text(html, encoding="utf-8")
            accessed = today

        page, stats = parse_page(html)
        doc = {
            "doc_id": slug,
            "title": page["title"],
            "topic": meta["topic"],
            "text": page["text"],
            "url": sources["base_url"] + slug,
            "updated_at": page["updated_at"],
            "accessed_at": accessed,
            "source": SOURCE_NAME,
        }
        existing[slug] = doc
        problems = [k for k in ("title", "text", "updated_at") if not doc[k]]
        report.append({"no": meta["no"], "doc_id": slug, "chars": len(doc["text"]), **stats, "problems": problems})
        flag = f"  PERIKSA: {', '.join(problems)}" if problems else ""
        extra = f", {stats['images_skipped']} gambar dilewati" if stats["images_skipped"] else ""
        print(f"[{i:02d}/{len(docs_meta)}] {slug}: {len(doc['text'])} karakter{extra}{flag}")

    order = [d["slug"] for d in sources["dokumen"]]
    docs = [existing[s] for s in order if s in existing]
    apply_revisions(docs)
    DOCS_FILE.write_text(json.dumps(docs, ensure_ascii=False, indent=2), encoding="utf-8")
    REPORT_FILE.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    lengths = [len(d["text"]) for d in docs]
    print(f"\nTersimpan {len(docs)} dokumen ke {DOCS_FILE.relative_to(BASE_DIR)}"
          f" (panjang teks {min(lengths)}–{max(lengths)} karakter).")
    with_images = [r["doc_id"] for r in report if r["images_skipped"]]
    if with_images:
        print(f"Halaman dengan gambar yang tidak terambil ({len(with_images)}): {', '.join(with_images)}")


# ---------------------------------------------------------------- revisi validasi pakar
REVISIONS_FILE = KNOWLEDGE_DIR / "revisi_validasi.json"


def apply_revisions(docs: list[dict]) -> int:
    """Ganti kalimat yang dikoreksi petugas pajak (revisi_validasi.json) dan catat di field 'revisi_validasi'."""
    if not REVISIONS_FILE.exists():
        return 0
    data = json.loads(REVISIONS_FILE.read_text(encoding="utf-8"))
    by_id = {d["doc_id"]: d for d in docs}
    applied = 0
    for rev in data["revisi"]:
        doc = by_id.get(rev["doc_id"])
        if doc is None:
            continue
        log = doc.setdefault("revisi_validasi", [])
        entry = {"tanggal": data["tanggal"], "butir": rev["butir"], "sebelum": rev["sebelum"], "sesudah": rev["sesudah"]}
        if rev["sebelum"] in doc["text"]:
            doc["text"] = doc["text"].replace(rev["sebelum"], rev["sesudah"])
            applied += 1
        elif rev["sesudah"] not in doc["text"]:
            print(f"PERINGATAN revisi {rev['doc_id']}: kalimat asli tidak ditemukan (halaman sumber berubah?), periksa ulang.")
            continue
        if entry not in log:
            log.append(entry)
    return applied


def cmd_revise(_: argparse.Namespace) -> None:
    docs = json.loads(DOCS_FILE.read_text(encoding="utf-8"))
    n = apply_revisions(docs)
    DOCS_FILE.write_text(json.dumps(docs, ensure_ascii=False, indent=2), encoding="utf-8")
    revised = [d["doc_id"] for d in docs if d.get("revisi_validasi")]
    print(f"{n} revisi baru diterapkan; halaman berrevisi ({len(revised)}): {', '.join(revised)}")


# ---------------------------------------------------------------- chunking + indexing
def make_chunks(doc: dict) -> list[str]:
    """Halaman <= 2.000 karakter utuh; lebih panjang dipecah 1.500/200 dengan awalan judul dan pertanyaan."""
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    text, title = doc["text"], doc["title"]
    if len(text) <= config.CHUNK_WHOLE_MAX:
        return [f"Judul: {title}\n{text}"]
    question = next((ln for ln in text.split("\n") if ln.startswith("Q:")), "")
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=config.CHUNK_SIZE,
        chunk_overlap=config.CHUNK_OVERLAP,
        separators=["\n\n", "\n", ". ", " ", ""],  # paragraf/butir daftar lebih dulu, lalu kalimat
    )
    chunks = []
    for part in splitter.split_text(text):
        head = f"Judul: {title}"
        if not part.startswith("Q:"):
            head += f"\n{question}\n(lanjutan)"
        chunks.append(f"{head}\n{part}")
    return chunks


def cmd_index(args: argparse.Namespace) -> None:
    import db
    from embeddings import embed_documents

    docs = json.loads(DOCS_FILE.read_text(encoding="utf-8"))
    ids, texts, metas = [], [], []
    for doc in docs:
        parts = make_chunks(doc)
        for i, chunk in enumerate(parts):
            ids.append(f"{doc['doc_id']}#{i}")
            texts.append(chunk)
            metas.append({
                "doc_id": doc["doc_id"], "title": doc["title"], "topic": doc["topic"], "url": doc["url"],
                "chunk_index": i, "n_chunks": len(parts),
                "updated_at": doc["updated_at"] or "", "accessed_at": doc["accessed_at"],
            })
    split_docs = sorted({m["doc_id"] for m in metas if m["n_chunks"] > 1})
    print(f"{len(docs)} dokumen -> {len(texts)} chunk ({len(docs) - len(split_docs)} utuh, {len(split_docs)} dipecah)")
    CHUNKS_FILE.write_text(json.dumps([{"id": i, "text": t, **m} for i, t, m in zip(ids, texts, metas)],
                                      ensure_ascii=False, indent=2), encoding="utf-8")
    if args.dry_run:
        print(f"Dry run: chunk disimpan ke {CHUNKS_FILE.relative_to(BASE_DIR)}, embedding tidak dibuat.")
        return

    t0 = time.time()
    vectors = embed_documents(texts)
    col = db.reset_collection()
    col.add(ids=ids, documents=texts, embeddings=vectors, metadatas=metas)
    print(f"Embedding {len(vectors)} chunk ({len(vectors[0])} dimensi) selesai dalam {time.time() - t0:.1f} detik; "
          f"koleksi '{col.name}' berisi {col.count()} vektor.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Pengumpulan basis pengetahuan TaxLink")
    sub = parser.add_subparsers(dest="command", required=True)
    p_scrape = sub.add_parser("scrape", help="ambil dan bersihkan halaman Coretaxpedia")
    p_scrape.add_argument("--from-cache", action="store_true", help="olah ulang dari data/knowledge/raw tanpa mengunduh")
    p_scrape.add_argument("--only", nargs="+", metavar="SLUG", help="hanya proses slug tertentu")
    p_scrape.set_defaults(func=cmd_scrape)
    sub.add_parser("revise", help="terapkan revisi validasi pakar ke tax_docs.json").set_defaults(func=cmd_revise)
    p_index = sub.add_parser("index", help="chunking, embedding, dan penyimpanan ke ChromaDB")
    p_index.add_argument("--dry-run", action="store_true", help="hanya buat chunk tanpa memanggil API")
    p_index.set_defaults(func=cmd_index)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
