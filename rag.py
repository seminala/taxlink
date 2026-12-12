"""TaxLink — pipeline Retrieval-Augmented Generation (Gambar 3 BAB III).

Alur: pemeriksaan cakupan -> embedding kueri -> top-k ChromaDB -> ambang kemiripan
-> (fallback tanpa LLM | prompt + Gemini) -> jawaban + URL sumber dari metadata chunk.
"""
import time
from dataclasses import asdict, dataclass, field

from google.genai import errors, types

import config
import db
import guard
from embeddings import embed_query, gemini

SYSTEM_PROMPT = (
    "Anda adalah TaxLink, asisten informasi untuk pelaporan SPT Tahunan Orang Pribadi melalui Coretax DJP.\n"
    "Gunakan HANYA informasi yang tersedia dalam konteks. Setiap klaim dalam jawaban harus didukung oleh konteks.\n"
    "Jika informasi tidak tersedia dalam konteks, nyatakan bahwa informasi tersebut belum tersedia dalam basis pengetahuan TaxLink "
    f"dan arahkan pengguna ke kanal resmi DJP ({config.DJP_CHANNELS}). Jangan menebak atau menyimpulkan dari informasi lain yang tidak relevan.\n"
    "Jangan menghitung pajak, jangan memeriksa isian SPT, dan jangan memberikan rekomendasi perpajakan personal. "
    "Jangan menjawab pertanyaan tentang SPT Badan, PPN, atau faktur pajak. Jangan meminta atau memproses data pribadi.\n"
    "Untuk pertanyaan berbentuk kasus, jelaskan ketentuan umum dari konteks tanpa memutuskan kondisi pajak pengguna.\n"
    "Jawab dalam Bahasa Indonesia yang jelas dan mudah dipahami. Jika melibatkan langkah-langkah, tampilkan dalam poin bernomor. "
    "Jelaskan istilah teknis secara singkat. Gunakan **teks tebal** untuk nama menu atau tombol. "
    "Jika konteks memuat tabel (baris yang kolomnya dipisahkan tanda |) yang relevan dengan pertanyaan, sajikan sebagai "
    "tabel Markdown lengkap dengan baris judul kolom, salin seluruh baris dan isi sel apa adanya dari konteks, lalu "
    "sampaikan catatan atau pengecualian yang menyertai tabel tersebut. "
    "Jangan menuliskan URL atau nomor sumber di dalam jawaban karena sumber ditampilkan terpisah."
)

FALLBACK = (
    "Maaf, informasi tersebut belum tersedia dalam basis pengetahuan TaxLink, yang bersumber dari halaman Coretaxpedia terpilih.\n\n"
    f"Silakan cek informasi resmi melalui {config.DJP_CHANNELS}."
)
NOT_AVAILABLE_MARKER = "belum tersedia dalam basis pengetahuan"


@dataclass
class Source:
    title: str
    url: str


@dataclass
class Answer:
    answer: str
    status: str  # answered | fallback | refused | not_in_context
    sources: list[Source] = field(default_factory=list)
    category: str | None = None  # kategori penolakan guard
    contexts: list[dict] = field(default_factory=list)  # chunk yang dipakai (untuk evaluasi RAGAS)
    latency_ms: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


def retrieve(question: str, k: int = config.TOP_K) -> list[dict]:
    """Ambil top-k chunk beserta skor kemiripan cosine (1 - jarak)."""
    res = db.get_collection().query(
        query_embeddings=[embed_query(question)], n_results=k,
        include=["documents", "metadatas", "distances"],
    )
    hits = []
    for doc, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
        hits.append({"text": doc, "score": round(1 - dist, 4), **meta})
    return hits


def build_prompt(question: str, hits: list[dict]) -> str:
    blocks = [f"[Dokumen {i}] {h['title']}\n{h['text']}" for i, h in enumerate(hits, 1)]
    return "Konteks:\n\n" + "\n\n---\n\n".join(blocks) + f"\n\nPertanyaan:\n{question}"


def generate(prompt: str, retries: int = config.GENERATE_RETRIES) -> str:
    cfg = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        max_output_tokens=config.MAX_OUTPUT_TOKENS,
        thinking_config=types.ThinkingConfig(thinking_level=config.THINKING_LEVEL),
    )
    for attempt in range(retries + 1):
        try:
            resp = gemini().models.generate_content(model=config.GEMINI_MODEL, contents=prompt, config=cfg)
            return (resp.text or "").strip()
        except errors.APIError as exc:
            if exc.code in (429, 500, 503, 504) and attempt < retries:
                time.sleep(2 ** (attempt + 1))  # 2, 4, ... detik
                continue
            raise
    return ""


def _sources(hits: list[dict]) -> list[Source]:
    seen, out = set(), []
    for h in hits:
        if h["url"] not in seen:
            seen.add(h["url"])
            out.append(Source(title=h["title"], url=h["url"]))
    return out


def answer(question: str) -> Answer:
    t0 = time.time()
    done = lambda a: (setattr(a, "latency_ms", int((time.time() - t0) * 1000)), a)[1]

    blocked = guard.check(question)
    if blocked:
        return done(Answer(answer=blocked.message, status="refused", category=blocked.category))

    hits = retrieve(question)
    relevant = [h for h in hits if h["score"] >= config.SIMILARITY_THRESHOLD]
    contexts = [{"id": f"{h['doc_id']}#{h['chunk_index']}", "score": h["score"], "text": h["text"]} for h in hits]
    if not relevant:
        return done(Answer(answer=FALLBACK, status="fallback", contexts=contexts))

    text = generate(build_prompt(question, relevant))
    if not text:
        text = FALLBACK
    status = "not_in_context" if NOT_AVAILABLE_MARKER in text.lower() else "answered"
    sources = [] if status == "not_in_context" else _sources(relevant)
    return done(Answer(answer=text, status=status, sources=sources,
                       contexts=[c for c in contexts if c["score"] >= config.SIMILARITY_THRESHOLD]))


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    q = " ".join(sys.argv[1:]) or "Bagaimana cara mendapatkan kode otorisasi DJP?"
    a = answer(q)
    print(f"[{a.status}] {a.latency_ms} ms\n{a.answer}\n")
    for c in a.contexts:
        print(f"  {c['score']:.3f}  {c['id']}")
    for s in a.sources:
        print(f"  sumber: {s.title} — {s.url}")
