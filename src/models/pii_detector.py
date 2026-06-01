"""PII detection and redaction using regex patterns + NER entity cross-referencing."""

import logging
import re

from ..pipeline.state import PIISpan

logger = logging.getLogger(__name__)

# Regex-based PII patterns
_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")),
    ("PHONE", re.compile(r"\b(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("CREDIT_CARD", re.compile(r"\b(?:4\d{12}(?:\d{3})?|5[1-5]\d{14}|3[47]\d{13}|6011\d{12})\b")),
    ("IP_ADDRESS", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    ("DATE_OF_BIRTH", re.compile(r"\bDOB[:\s]+\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4}\b", re.IGNORECASE)),
    ("PASSPORT", re.compile(r"\b[A-Z]{1,2}\d{6,9}\b")),
    (
        "BANK_ACCOUNT",
        re.compile(r"\b(?:account|acct)[#:\s]+\d{8,17}\b", re.IGNORECASE),
    ),
]

# Replacement tokens
_REDACTION_MAP = {
    "EMAIL": "[EMAIL]",
    "PHONE": "[PHONE]",
    "SSN": "[SSN]",
    "CREDIT_CARD": "[CREDIT_CARD]",
    "IP_ADDRESS": "[IP_ADDRESS]",
    "DATE_OF_BIRTH": "[DOB]",
    "PASSPORT": "[PASSPORT]",
    "BANK_ACCOUNT": "[BANK_ACCOUNT]",
}


class PIIDetector:
    def detect_and_redact(self, text: str) -> tuple[list[PIISpan], str]:
        """
        Find PII spans via regex and return (spans, redacted_text).
        Spans are returned in document order; redaction replaces each match with
        a typed placeholder so downstream indexing avoids storing raw PII.
        """
        spans: list[PIISpan] = []

        for label, pattern in _PATTERNS:
            for match in pattern.finditer(text):
                spans.append(
                    PIISpan(
                        text=match.group(),
                        label=label,
                        start=match.start(),
                        end=match.end(),
                        redacted_as=_REDACTION_MAP[label],
                    )
                )

        spans.sort(key=lambda s: s["start"])

        # Build redacted text by replacing spans from right to left to preserve offsets
        redacted = list(text)
        for span in reversed(spans):
            redacted[span["start"] : span["end"]] = list(span["redacted_as"])

        redacted_text = "".join(redacted)

        if spans:
            labels = [s["label"] for s in spans]
            logger.info("PII detected: %s", ", ".join(set(labels)))

        return spans, redacted_text
