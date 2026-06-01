"""
SQS worker — polls for S3 event notifications and runs the pipeline.

S3 → SQS event structure:
  {
    "s3": {
      "object": {"key": "uploads/contract_2024.pdf"},
      "bucket": {"name": "doc-intelligence-uploads"}
    }
  }
"""

import asyncio
import logging
import os
import signal
import threading
import urllib.parse
import uuid

import structlog

from ..src.aws.sqs import SQSConsumer, SQSMessage
from ..src.config import get_settings
from ..src.pipeline.graph import pipeline
from ..src.pipeline.state import DocumentState

log = structlog.get_logger()


def _infer_file_type(key: str) -> str:
    ext = os.path.splitext(key)[1].lower().lstrip(".")
    return ext if ext in {"pdf", "docx", "txt"} else "txt"


def handle_message(msg: SQSMessage) -> None:
    body = msg.body
    s3_info = body.get("s3", {})
    key = urllib.parse.unquote_plus(s3_info.get("object", {}).get("key", ""))
    if not key:
        log.warning("No S3 key in message", message_id=msg.message_id)
        return

    doc_id = str(uuid.uuid5(uuid.NAMESPACE_URL, key))
    file_type = _infer_file_type(key)

    log.info("Processing document", doc_id=doc_id, s3_key=key, file_type=file_type)

    initial: DocumentState = {
        "document_id": doc_id,
        "s3_key": key,
        "file_type": file_type,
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

    result: DocumentState = asyncio.run(pipeline.ainvoke(initial))
    log.info(
        "Pipeline complete",
        doc_id=doc_id,
        status=result["status"],
        doc_type=result.get("document_type"),
        entities=len(result.get("entities") or []),
        pii_risk=result.get("pii_risk_level"),
        chunks=result.get("chunk_count"),
        errors=result.get("errors"),
    )


def main() -> None:
    cfg = get_settings()
    cfg.apply_langsmith_env()

    logging.basicConfig(level=cfg.log_level.upper())
    log.info("Starting SQS worker", queue=cfg.sqs_queue_url)

    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())

    consumer = SQSConsumer()
    consumer.run(handle_message, stop_event=stop)
    log.info("Worker stopped")


if __name__ == "__main__":
    main()
