from typing import Any, Optional

from pydantic import BaseModel, Field


class ProcessRequest(BaseModel):
    document_id: str = Field(..., description="Unique identifier for the document")
    s3_key: str = Field(..., description="S3 object key (path within the bucket)")
    file_type: str = Field(..., description="File type: pdf | docx | txt")


class ProcessResponse(BaseModel):
    document_id: str
    status: str
    document_type: Optional[str] = None
    entity_count: Optional[int] = None
    pii_risk_level: Optional[str] = None
    chunk_count: Optional[int] = None
    errors: list[str] = []


class DocumentMetadata(BaseModel):
    document_id: str
    s3_key: str
    file_type: str
    document_type: Optional[str]
    classification_scores: Optional[dict[str, float]]
    page_count: Optional[int]
    word_count: Optional[int]
    entity_count: Optional[int]
    entities: Optional[list[dict[str, str]]]
    pii_risk_level: Optional[str]
    pii_span_count: Optional[int]
    chunk_count: Optional[int]
    embeddings_stored: bool
    status: str
    created_at: Optional[str]


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=1, description="Natural language query")
    k: int = Field(5, ge=1, le=20, description="Number of chunks to retrieve")
    document_type: Optional[str] = Field(None, description="Filter by document type")


class QueryResult(BaseModel):
    text: str
    doc_id: str
    s3_key: str
    document_type: Optional[str]
    chunk_index: int
    score: float


class QueryResponse(BaseModel):
    results: list[QueryResult]
    query: str
    total: int


class HealthResponse(BaseModel):
    status: str
    documents_in_index: int
