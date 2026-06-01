import logging
from contextlib import asynccontextmanager

import chromadb
from fastapi import FastAPI, HTTPException, Query as QueryParam
from langchain_openai import OpenAIEmbeddings

from ..config import get_settings
from ..pipeline.graph import pipeline
from ..pipeline.state import DocumentState
from .schemas import (
    DocumentMetadata,
    HealthResponse,
    ProcessRequest,
    ProcessResponse,
    QueryRequest,
    QueryResponse,
    QueryResult,
)

logger = logging.getLogger(__name__)

_collection: chromadb.Collection | None = None
_embedder: OpenAIEmbeddings | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _collection, _embedder
    cfg = get_settings()
    cfg.apply_langsmith_env()
    client = chromadb.PersistentClient(path=cfg.chroma_persist_dir)
    _collection = client.get_or_create_collection("documents", metadata={"hnsw:space": "cosine"})
    _embedder = OpenAIEmbeddings(model=cfg.embedding_model, openai_api_key=cfg.openai_api_key)
    logger.info("API ready — %d chunks in index", _collection.count())
    yield


app = FastAPI(
    title="Document Intelligence API",
    description="LangGraph-powered document ingestion with HuggingFace classification, NER, and PII detection.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.post("/process", response_model=ProcessResponse)
async def process_document(req: ProcessRequest) -> ProcessResponse:
    """
    Trigger the full LangGraph pipeline for a document already uploaded to S3.
    Runs: extract → classify → NER → PII detection → embed → DynamoDB write.
    """
    initial: DocumentState = {
        "document_id": req.document_id,
        "s3_key": req.s3_key,
        "file_type": req.file_type,
        "raw_text": None,
        "page_count": None,
        "word_count": None,
        "document_type": None,
        "classification_scores": None,
        "entities": None,
        "pii_spans": None,
        "redacted_text": None,
        "pii_risk_level": None,
        "chunks": None,
        "chunk_count": None,
        "embeddings_stored": False,
        "metadata": None,
        "errors": [],
        "status": "processing",
        "processing_ms": None,
    }

    try:
        result: DocumentState = await pipeline.ainvoke(initial)
    except Exception as e:
        logger.exception("Pipeline error for %s", req.document_id)
        raise HTTPException(status_code=500, detail=str(e))

    return ProcessResponse(
        document_id=result["document_id"],
        status=result["status"],
        document_type=result.get("document_type"),
        entity_count=len(result.get("entities") or []),
        pii_risk_level=result.get("pii_risk_level"),
        chunk_count=result.get("chunk_count"),
        errors=result.get("errors", []),
    )


@app.post("/query", response_model=QueryResponse)
async def query_documents(req: QueryRequest) -> QueryResponse:
    """Vector search over processed documents."""
    cfg = get_settings()
    embedding = _embedder.embed_query(req.query)

    where_filter = {}
    if req.document_type:
        where_filter["document_type"] = {"$eq": req.document_type}

    results = _collection.query(
        query_embeddings=[embedding],
        n_results=req.k,
        where=where_filter or None,
        include=["documents", "metadatas", "distances"],
    )

    hits: list[QueryResult] = []
    for text, meta, dist in zip(
        results["documents"][0],
        results["metadatas"][0],
        results["distances"][0],
    ):
        hits.append(
            QueryResult(
                text=text,
                doc_id=meta.get("doc_id", ""),
                s3_key=meta.get("s3_key", ""),
                document_type=meta.get("document_type"),
                chunk_index=meta.get("chunk_index", 0),
                score=round(1 - dist, 4),  # cosine similarity
            )
        )

    return QueryResponse(results=hits, query=req.query, total=len(hits))


@app.get("/document/{document_id}", response_model=DocumentMetadata)
async def get_document(document_id: str) -> DocumentMetadata:
    from ..aws.dynamodb import DynamoDBStore
    store = DynamoDBStore()
    item = store.get_document(document_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Document {document_id!r} not found")
    return DocumentMetadata(**item)


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok", documents_in_index=_collection.count())
