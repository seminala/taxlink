"""TaxLink — pembuatan embedding dengan gemini-embedding-001.

Dokumen memakai tipe tugas RETRIEVAL_DOCUMENT dan kueri memakai RETRIEVAL_QUERY.
Dimensi 768 tidak dinormalisasi otomatis oleh model, sehingga vektor dinormalisasi di sini.
"""
import math

from google import genai
from google.genai import types

import config

_client = None
BATCH = 50


def gemini() -> genai.Client:
    global _client
    if _client is None:
        # batas waktu HTTP agar permintaan tidak menggantung saat layanan model sedang padat
        _client = genai.Client(api_key=config.require_api_key(),
                                http_options=types.HttpOptions(timeout=config.HTTP_TIMEOUT_MS))
    return _client


def _normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _embed(texts: list[str], task_type: str) -> list[list[float]]:
    out: list[list[float]] = []
    for i in range(0, len(texts), BATCH):
        resp = gemini().models.embed_content(
            model=config.EMBEDDING_MODEL,
            contents=texts[i:i + BATCH],
            config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=config.EMBEDDING_DIM),
        )
        out.extend(_normalize(e.values) for e in resp.embeddings)
    return out


def embed_documents(texts: list[str]) -> list[list[float]]:
    return _embed(texts, "RETRIEVAL_DOCUMENT")


def embed_query(text: str) -> list[float]:
    return _embed([text], "RETRIEVAL_QUERY")[0]
