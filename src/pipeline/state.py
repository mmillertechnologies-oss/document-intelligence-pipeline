from operator import add
from typing import Annotated, Any, Optional

from typing_extensions import TypedDict


class Entity(TypedDict):
    text: str
    label: str       # ORG, PER, LOC, DATE, MONEY, etc.
    start: int
    end: int
    score: float


class PIISpan(TypedDict):
    text: str
    label: str       # EMAIL, PHONE, SSN, CREDIT_CARD, etc.
    start: int
    end: int
    redacted_as: str


class DocumentState(TypedDict):
    # --- Input ---
    document_id: str
    s3_key: str
    file_type: str           # pdf | docx | txt

    # --- Extraction ---
    raw_text: Optional[str]
    page_count: Optional[int]
    word_count: Optional[int]

    # --- Classification ---
    document_type: Optional[str]   # contract | invoice | report | email | policy | other
    classification_scores: Optional[dict[str, float]]

    # --- Entity extraction ---
    entities: Optional[list[Entity]]

    # --- PII detection ---
    pii_spans: Optional[list[PIISpan]]
    redacted_text: Optional[str]
    pii_risk_level: Optional[str]  # none | low | medium | high

    # --- Embeddings / vector store ---
    chunks: Optional[list[str]]
    chunk_count: Optional[int]
    embeddings_stored: bool

    # --- Final metadata written to DynamoDB ---
    metadata: Optional[dict[str, Any]]

    # --- Bookkeeping ---
    errors: Annotated[list[str], add]   # accumulates across nodes
    status: str                          # processing | completed | failed
    processing_ms: Optional[float]
