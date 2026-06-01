import logging
from typing import Any

import chromadb
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from ..config import get_settings

logger = logging.getLogger(__name__)

_client: chromadb.PersistentClient | None = None
_collection: chromadb.Collection | None = None
_embedder: OpenAIEmbeddings | None = None


def _get_collection() -> chromadb.Collection:
    global _client, _collection
    if _collection is None:
        cfg = get_settings()
        _client = chromadb.PersistentClient(path=cfg.chroma_persist_dir)
        _collection = _client.get_or_create_collection(
            "documents",
            metadata={"hnsw:space": "cosine"},
        )
    return _collection


def _get_embedder() -> OpenAIEmbeddings:
    global _embedder
    if _embedder is None:
        cfg = get_settings()
        _embedder = OpenAIEmbeddings(
            model=cfg.embedding_model,
            openai_api_key=cfg.openai_api_key,
        )
    return _embedder


def chunk_and_embed(
    doc_id: str,
    text: str,
    metadata: dict[str, Any],
) -> list[str]:
    """
    Chunk text → embed with OpenAI → upsert to ChromaDB.
    Returns list of chunk texts that were indexed.
    """
    cfg = get_settings()
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=cfg.chunk_size,
        chunk_overlap=cfg.chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    chunks = splitter.split_text(text)
    if not chunks:
        return []

    embedder = _get_embedder()
    collection = _get_collection()

    # Batch embed (OpenAI allows up to 2048 inputs per request)
    embeddings = embedder.embed_documents(chunks)

    ids = [f"{doc_id}::chunk::{i}" for i in range(len(chunks))]
    chunk_metadata = [{**metadata, "chunk_index": i, "doc_id": doc_id} for i in range(len(chunks))]

    collection.upsert(
        ids=ids,
        embeddings=embeddings,
        documents=chunks,
        metadatas=chunk_metadata,
    )

    logger.info("Upserted %d chunks for doc_id=%s", len(chunks), doc_id)
    return chunks
