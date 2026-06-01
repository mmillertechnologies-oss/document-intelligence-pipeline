"""Unit tests for pipeline nodes using moto for AWS mocking."""

import pytest
from unittest.mock import MagicMock, patch

from src.pipeline.state import DocumentState
from src.models.pii_detector import PIIDetector


def _base_state(**kwargs) -> DocumentState:
    defaults = {
        "document_id": "test-doc-001",
        "s3_key": "uploads/test.pdf",
        "file_type": "pdf",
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
    defaults.update(kwargs)
    return defaults  # type: ignore[return-value]


class TestPIIDetector:
    def test_email_detection(self):
        detector = PIIDetector()
        text = "Contact john.doe@example.com for more info."
        spans, redacted = detector.detect_and_redact(text)
        assert any(s["label"] == "EMAIL" for s in spans)
        assert "[EMAIL]" in redacted
        assert "john.doe@example.com" not in redacted

    def test_ssn_detection(self):
        detector = PIIDetector()
        text = "SSN: 123-45-6789"
        spans, redacted = detector.detect_and_redact(text)
        assert any(s["label"] == "SSN" for s in spans)
        assert "[SSN]" in redacted

    def test_phone_detection(self):
        detector = PIIDetector()
        text = "Call us at (555) 867-5309"
        spans, redacted = detector.detect_and_redact(text)
        assert any(s["label"] == "PHONE" for s in spans)

    def test_no_pii(self):
        detector = PIIDetector()
        text = "The quick brown fox jumps over the lazy dog."
        spans, redacted = detector.detect_and_redact(text)
        assert spans == []
        assert redacted == text

    def test_multiple_pii_types(self):
        detector = PIIDetector()
        text = "Email: alice@corp.com  SSN: 987-65-4320  Phone: 555-123-4567"
        spans, redacted = detector.detect_and_redact(text)
        labels = {s["label"] for s in spans}
        assert "EMAIL" in labels
        assert "SSN" in labels
        assert "PHONE" in labels

    def test_redaction_preserves_length_order(self):
        detector = PIIDetector()
        text = "A: alice@corp.com B: bob@org.net"
        _, redacted = detector.detect_and_redact(text)
        assert "[EMAIL]" in redacted
        # Should have two redactions
        assert redacted.count("[EMAIL]") == 2


class TestPipelineNodes:
    @patch("src.pipeline.nodes.S3Client")
    def test_extract_text_s3_failure(self, mock_s3_cls):
        from src.pipeline.nodes import extract_text_node
        mock_s3 = MagicMock()
        mock_s3.download_bytes.side_effect = RuntimeError("Access denied")
        mock_s3_cls.return_value = mock_s3

        state = _base_state()
        result = extract_text_node(state)

        assert result["status"] == "failed"
        assert any("s3_download_failed" in e for e in result["errors"])

    def test_detect_pii_no_text(self):
        from src.pipeline.nodes import detect_pii_node
        state = _base_state(raw_text=None)
        result = detect_pii_node(state)
        assert result["pii_spans"] == []
        assert result["pii_risk_level"] == "none"

    def test_classify_no_text(self):
        from src.pipeline.nodes import classify_document_node
        state = _base_state(raw_text=None)
        result = classify_document_node(state)
        assert result["document_type"] == "unknown"


class TestGraphRouting:
    def test_pipeline_routes_to_store_on_failure(self):
        """If extraction fails, pipeline should still call store_metadata (marks as failed)."""
        from src.pipeline.graph import _should_continue
        failed_state = _base_state(status="failed")
        assert _should_continue(failed_state) == "store_metadata"

    def test_pipeline_routes_to_classify_on_success(self):
        from src.pipeline.graph import _should_continue
        ok_state = _base_state(status="processing", raw_text="Some text here.")
        assert _should_continue(ok_state) == "classify"
