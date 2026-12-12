"""TaxLink — backend FastAPI.

Menyajikan antarmuka web dan endpoint /api/chat:
- mode "tanya"  -> pipeline RAG (rag.py)
- mode "kamus"  -> Kamus Istilah tanpa AI (glossary.py)

Menjalankan server:
    .venv\\Scripts\\python -m uvicorn main:app --reload
lalu buka http://127.0.0.1:8000
"""
import logging
from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import glossary
import rag

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
log = logging.getLogger("taxlink")

app = FastAPI(title="TaxLink", version="0.2.0")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    mode: Literal["tanya", "kamus"] = "tanya"


class Source(BaseModel):
    title: str
    url: str


class Term(BaseModel):
    istilah: str
    definisi: str


class ChatResponse(BaseModel):
    answer: str
    status: str
    sources: list[Source] = []
    category: str | None = None
    term: Term | None = None
    suggestions: list[str] = []
    latency_ms: int = 0


def kamus(query: str) -> ChatResponse:
    term, suggestions = glossary.lookup(query)
    if term:
        return ChatResponse(answer="", status="glossary",
                            term=Term(istilah=term["istilah"], definisi=term["definisi"]),
                            sources=[Source(title=term["sumber"], url=term["url"])])
    hint = " Mungkin maksud Anda:" if suggestions else ""
    return ChatResponse(
        answer=f"Istilah \"{query}\" belum ada di Kamus Istilah TaxLink.{hint}",
        status="not_found", suggestions=suggestions,
    )


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    if req.mode == "kamus":
        return kamus(req.message.strip())
    try:
        result = rag.answer(req.message.strip())
    except Exception:
        # Pertanyaan pengguna tidak dicatat ke log agar data yang terlanjur diketik tidak tersimpan.
        log.exception("Pipeline RAG gagal")
        return JSONResponse(status_code=503, content={
            "answer": "Maaf, TaxLink sedang tidak dapat menyusun jawaban karena layanan model sedang sibuk atau tidak tersedia. Silakan coba lagi beberapa saat lagi.",
            "status": "error", "sources": [],
        })
    data = result.to_dict()
    data.pop("contexts", None)  # konteks hanya dipakai untuk evaluasi, tidak dikirim ke peramban
    return data
