"""LangGraph pipeline node functions. Each receives DocumentState and returns a partial update."""

import io
import logging
import time
from typing import Any

from langsmith import traceable

from ..aws.dynamodb import DynamoDBStore
from ..aws.s3 import S3Client
from ..embeddings.embedder import chunk_and_embed
from ..extractors.docx import DocxExtractor
from ..extractors.pdf import PdfExtractor
from ..models.classifier import DocumentClassifier
from ..models.ner import NERExtractor
from ..models.pii_detector import PIIDetector
from .state import DocumentState

logger = logging.getLogger(__name__)

_classifier: DocumentClassifier | None = None
_ner: NERExtractor | None = None
_pii: PIIDetector | None = None


def _get_models() -> tuple[DocumentClassifier, NERExtractor, PIIDetector]:
    global _classifier, _ner, _pii
    if _classifier is None:
        _classifier = DocumentClassifier()
    if _ner is None:
        _ner = NERExtractor()
    if _pii is None:
        _pii = PIIDetector()
    return _classifier, _ner, _pii


@traceable(name="extract_text")
def extract_text_node(state: DocumentState) -> dict[str, Any]:
    """Download from S3 and extract raw text based on file type."""
    t0 = time.perf_counter()
    s3 = S3Client()
    try:
        file_bytes = s3.download_bytes(state["s3_key"])
    except Exception as e:
        logger.error("S3 download failed for %s: %s", state["s3_key"], e)
        return {"errors": [f"s3_download_failed: {e}"], "status": "failed"}

    file_type = state["file_type"].lower()
    try:
        if file_type == "pdf":
            extractor = PdfExtractor()
            text, pages = extractor.extract(io.BytesIO(file_bytes))
        elif file_type == "docx":
            extractor = DocxExtractor()
            text, pages = extractor.extract(io.BytesIO(file_bytes))
        else:
            text = file_bytes.decode("utf-8", errors="replace")
            pages = 1
    except Exception as e:
        logger.error("Extraction failed for %s: %s", state["document_id"], e)
        return {"errors": [f"extraction_failed: {e}"], "status": "failed"}

    ms = (time.perf_counter() - t0) * 1000
    logger.info("Extracted %d chars from %s in %.0fms", len(text), state["document_id"], ms)
    return {
        "raw_text": text,
        "page_count": pages,
        "word_count": len(text.split()),
        "status": "processing",
    }


@traceable(name="classify_document")
def classify_document_node(state: DocumentState) -> dict[str, Any]:
    """Zero-shot classify the document type using HuggingFace BART-MNLI."""
    if not state.get("raw_text"):
        return {"errors": ["classify_skipped: no raw_text"], "document_type": "unknown"}

    classifier, _, _ = _get_models()
    # Use a 512-char sample for efficiency — enough for classification
    sample = state["raw_text"][:512]
    doc_type, scores = classifier.classify(sample)

    logger.info("Document %s classified as '%s'", state["document_id"], doc_type)
    return {"document_type": doc_type, "classification_scores": scores}


@traceable(name="extract_entities")
def extract_entities_node(state: DocumentState) -> dict[str, Any]:
    """Run HuggingFace BERT NER to extract named entities."""
    if not state.get("raw_text"):
        return {"entities": [], "errors": ["ner_skipped: no raw_text"]}

    _, ner, _ = _get_models()
    # Cap text length to avoid GPU OOM on huge documents
    text = state["raw_text"][:8192]
    entities = ner.extract(text)

    logger.info(
        "Extracted %d entities from %s",
        len(entities),
        state["document_id"],
    )
    return {"entities": entities}


@traceable(name="detect_pii")
def detect_pii_node(state: DocumentState) -> dict[str, Any]:
    """Detect and redact PII using regex + transformer-based detection."""
    if not state.get("raw_text"):
        return {"pii_spans": [], "redacted_text": "", "pii_risk_level": "none"}

    _, _, pii_detector = _get_models()
    spans, redacted = pii_detector.detect_and_redact(state["raw_text"])

    risk = "none"
    if spans:
        high_risk_labels = {"SSN", "CREDIT_CARD", "PASSPORT", "BANK_ACCOUNT"}
        if any(s["label"] in high_risk_labels for s in spans):
            risk = "high"
        elif len(spans) > 5:
            risk = "medium"
        else:
            risk = "low"

    logger.info(
        "PII scan on %s: %d spans, risk=%s", state["document_id"], len(spans), risk
    )
    return {"pii_spans": spans, "redacted_text": redacted, "pii_risk_level": risk}


@traceable(name="embed_and_store")
def embed_and_store_node(state: DocumentState) -> dict[str, Any]:
    """Chunk redacted text, embed it, and persist to ChromaDB."""
    # Use redacted text if available so PII isn't stored in the vector index
    text = state.get("redacted_text") or state.get("raw_text") or ""
    if not text.strip():
        return {
            "chunks": [],
            "chunk_count": 0,
            "embeddings_stored": False,
            "errors": ["embed_skipped: no text"],
        }

    chunks = chunk_and_embed(
        doc_id=state["document_id"],
        text=text,
        metadata={
            "document_type": state.get("document_type"),
            "s3_key": state["s3_key"],
            "file_type": state["file_type"],
        },
    )

    logger.info("Stored %d chunks for %s", len(chunks), state["document_id"])
    return {"chunks": chunks, "chunk_count": len(chunks), "embeddings_stored": True}


@traceable(name="store_metadata")
def store_metadata_node(state: DocumentState) -> dict[str, Any]:
    """Write all enriched metadata to DynamoDB."""
    metadata: dict[str, Any] = {
        "document_id": state["document_id"],
        "s3_key": state["s3_key"],
        "file_type": state["file_type"],
        "document_type": state.get("document_type", "unknown"),
        "classification_scores": state.get("classification_scores", {}),
        "page_count": state.get("page_count", 0),
        "word_count": state.get("word_count", 0),
        "entity_count": len(state.get("entities") or []),
        "entities": [
            {"text": e["text"], "label": e["label"]} for e in (state.get("entities") or [])[:50]
        ],
        "pii_risk_level": state.get("pii_risk_level", "none"),
        "pii_span_count": len(state.get("pii_spans") or []),
        "chunk_count": state.get("chunk_count", 0),
        "embeddings_stored": state.get("embeddings_stored", False),
        "errors": state.get("errors", []),
        "status": "completed",
    }

    try:
        store = DynamoDBStore()
        store.put_document_metadata(metadata)
    except Exception as e:
        logger.error("DynamoDB write failed for %s: %s", state["document_id"], e)
        return {
            "metadata": metadata,
            "status": "completed_with_errors",
            "errors": [f"dynamodb_write_failed: {e}"],
        }

    return {"metadata": metadata, "status": "completed"}
