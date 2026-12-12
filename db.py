"""TaxLink — akses vector database ChromaDB (persisten di ./chroma_db)."""
import chromadb
from chromadb.config import Settings

import config

_client = None


def client() -> chromadb.ClientAPI:
    global _client
    if _client is None:
        _client = chromadb.PersistentClient(path=str(config.CHROMA_DIR), settings=Settings(anonymized_telemetry=False))
    return _client


def get_collection():
    """Koleksi yang sudah dibangun oleh `ingest.py index`."""
    return client().get_collection(config.COLLECTION, embedding_function=None)


def reset_collection():
    """Hapus lalu buat ulang koleksi dengan metrik jarak cosine."""
    c = client()
    if config.COLLECTION in [col.name for col in c.list_collections()]:
        c.delete_collection(config.COLLECTION)
    return c.create_collection(
        config.COLLECTION,
        configuration={"hnsw": {"space": "cosine"}},
        embedding_function=None,
        metadata={"embedding_model": config.EMBEDDING_MODEL, "dimension": config.EMBEDDING_DIM},
    )
