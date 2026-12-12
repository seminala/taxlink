"""TaxLink — Kamus Istilah tanpa AI.

Mencari istilah pada static/data/istilah.json berdasarkan nama dan alias.
Tidak memanggil API apa pun, sehingga tetap berjalan saat layanan model sibuk.
"""
import json
import re
from difflib import get_close_matches
from functools import lru_cache

from config import GLOSSARY_FILE
PREFIXES = ("apa itu ", "apa yang dimaksud dengan ", "apa yang dimaksud ", "apa arti ", "arti ", "pengertian ", "definisi ", "maksud ")


def _norm(text: str) -> str:
    text = text.lower().strip()
    for p in PREFIXES:
        if text.startswith(p):
            text = text[len(p):]
    text = re.sub(r"[^\w\s/]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


@lru_cache(maxsize=1)
def _index() -> tuple[list[dict], dict[str, dict]]:
    data = json.loads(GLOSSARY_FILE.read_text(encoding="utf-8"))
    terms = [t for kat in data["kategori"] for t in kat["istilah"]]
    keys: dict[str, dict] = {}
    for t in terms:
        for k in [t["istilah"], *t.get("alias", [])]:
            keys.setdefault(_norm(k), t)
        # bentuk tanpa isi kurung, mis. "Data Unit Keluarga (DUK)" -> "data unit keluarga"
        keys.setdefault(_norm(re.sub(r"\(.*?\)", "", t["istilah"])), t)
    return terms, keys


def lookup(query: str) -> tuple[dict | None, list[str]]:
    """Kembalikan (istilah yang cocok, daftar saran). Saran diisi jika tidak ada yang cocok."""
    terms, keys = _index()
    q = _norm(query)
    if not q:
        return None, []
    if q in keys:
        return keys[q], []
    if len(q) >= 3:
        # kata kunci utuh di dalam kueri, mis. "tombol posting di coretax" -> "posting"
        for k in sorted(keys, key=len, reverse=True):
            if len(k) >= 3 and re.search(rf"\b{re.escape(k)}\b", q):
                return keys[k], []
    # salah ketik yang sangat mirip (mis. "kode biling") langsung dicocokkan
    best = get_close_matches(q, list(keys), n=1, cutoff=0.85)
    if best:
        return keys[best[0]], []
    close = get_close_matches(q, list(keys), n=6, cutoff=0.6)
    suggestions: list[str] = []
    for k in close:
        name = keys[k]["istilah"]
        if name not in suggestions:
            suggestions.append(name)
    return None, suggestions[:3]


def all_terms() -> list[dict]:
    return _index()[0]
