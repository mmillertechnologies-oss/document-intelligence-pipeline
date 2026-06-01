# Document Intelligence Pipeline

Production-grade, event-driven document processing system. Uploads to S3 trigger an SQS-driven **LangGraph** pipeline that extracts text, classifies document type with a HuggingFace zero-shot model, runs named entity recognition (NER), detects and redacts PII, embeds chunks into ChromaDB, and persists enriched metadata to DynamoDB — all with end-to-end **LangSmith** tracing.

**Stack:** Python · FastAPI · LangGraph · LangSmith · HuggingFace Transformers · AWS (S3 · SQS · DynamoDB) · ChromaDB · OpenAI Embeddings · Terraform · Docker

---

## Architecture

```
S3 (PDF/DOCX upload)
        │
        │  ObjectCreated event
        ▼
    SQS Queue ───────── Dead-Letter Queue (3 retries)
        │
        │  long-poll
        ▼
  SQS Worker / FastAPI POST /process
        │
        ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                         LangGraph StateGraph                                │
│                                                                             │
│  extract_text ──► classify_document ──► extract_entities ──► detect_pii    │
│      │                                       │                    │         │
│  pypdf / python-docx              BERT NER (HuggingFace)    regex + NER     │
│      │                           dslim/bert-base-NER        redaction       │
│      │                                                          │           │
│      └───────────────── (failure fast-path) ─────────────────► │           │
│                                                                  ▼          │
│                                                          embed_and_store    │
│                                                         OpenAI embeddings   │
│                                                           → ChromaDB        │
│                                                                  │          │
│                                                          store_metadata     │
│                                                           → DynamoDB        │
└─────────────────────────────────────────────────────────────────────────────┘
        │
        ▼
  LangSmith  ← full trace of every node run, inputs, outputs, latencies
```

---

## Demo

**Upload a contract to S3 and watch the pipeline process it:**

```bash
# Upload
aws s3 cp ./samples/vendor-contract.pdf s3://doc-intelligence-uploads/

# Pipeline runs automatically via SQS. Or trigger via API:
curl -s -X POST http://localhost:8000/process \
  -H "Content-Type: application/json" \
  -d '{
    "document_id": "contract-2024-001",
    "s3_key": "vendor-contract.pdf",
    "file_type": "pdf"
  }' | python -m json.tool
```

```json
{
  "document_id": "contract-2024-001",
  "status": "completed",
  "document_type": "contract",
  "entity_count": 47,
  "pii_risk_level": "medium",
  "chunk_count": 31,
  "errors": []
}
```

**Query processed documents with natural language:**

```bash
curl -s -X POST http://localhost:8000/query \
  -H "Content-Type: application/json" \
  -d '{
    "query": "What are the payment terms and termination clauses?",
    "k": 5,
    "document_type": "contract"
  }' | python -m json.tool
```

```json
{
  "results": [
    {
      "text": "Payment terms: Net-30 from date of invoice. Late payments accrue interest at 1.5% per month. Vendor may suspend services after 45 days of non-payment with 10 days written notice.",
      "doc_id": "contract-2024-001",
      "s3_key": "vendor-contract.pdf",
      "document_type": "contract",
      "chunk_index": 12,
      "score": 0.9134
    },
    {
      "text": "Either party may terminate this Agreement with 30 days written notice. Termination for cause (material breach) requires 15 days cure period before termination becomes effective.",
      "doc_id": "contract-2024-001",
      "s3_key": "vendor-contract.pdf",
      "document_type": "contract",
      "chunk_index": 19,
      "score": 0.8872
    }
  ],
  "query": "What are the payment terms and termination clauses?",
  "total": 2
}
```

**Retrieve enriched metadata for a processed document:**

```bash
curl -s http://localhost:8000/document/contract-2024-001 | python -m json.tool
```

```json
{
  "document_id": "contract-2024-001",
  "s3_key": "vendor-contract.pdf",
  "file_type": "pdf",
  "document_type": "contract",
  "classification_scores": {
    "contract": 0.9241,
    "legal": 0.0438,
    "policy": 0.0198
  },
  "page_count": 12,
  "word_count": 4831,
  "entity_count": 47,
  "entities": [
    {"text": "Acme Corporation", "label": "ORG"},
    {"text": "January 15, 2024", "label": "DATE"},
    {"text": "$450,000", "label": "MONEY"}
  ],
  "pii_risk_level": "medium",
  "pii_span_count": 4,
  "chunk_count": 31,
  "embeddings_stored": true,
  "status": "completed",
  "created_at": "2024-11-01T14:22:07+00:00"
}
```

**LangSmith trace — every node visible with latency breakdown:**

```
Run: process_document  [contract-2024-001]  1.84s total
  ├── extract_text         342ms  ✓  4,831 words / 12 pages
  ├── classify_document     891ms  ✓  contract (0.924)
  ├── extract_entities      412ms  ✓  47 entities (ORG, DATE, MONEY, LOC)
  ├── detect_pii             18ms  ✓  4 spans redacted (EMAIL × 2, PHONE × 2)
  ├── embed_and_store       147ms  ✓  31 chunks → ChromaDB
  └── store_metadata         31ms  ✓  DynamoDB write OK
```

---

## Quick Start

```bash
git clone https://github.com/mmillertechnologies-oss/document-intelligence-pipeline.git
cd document-intelligence-pipeline

python -m venv .venv && source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# Fill in OPENAI_API_KEY, LANGCHAIN_API_KEY, AWS credentials

# Start API + LocalStack (local AWS) with Docker Compose
docker-compose up

# Or run the API directly
uvicorn src.api.routes:app --reload
```

**Run tests:**

```bash
pytest tests/ -v
```

**Deploy AWS infrastructure:**

```bash
cd infra/terraform
terraform init
terraform apply -var="environment=dev"
```

---

## Pipeline Nodes

| Node | Model / Service | What It Does |
|------|----------------|------|
| `extract_text` | pypdf / python-docx | Downloads from S3, extracts text + page count |
| `classify_document` | `facebook/bart-large-mnli` | Zero-shot classification into 10 document types |
| `extract_entities` | `dslim/bert-base-NER` | Sliding-window NER (ORG, PER, LOC, DATE, MONEY) |
| `detect_pii` | Regex patterns | Detects + redacts EMAIL, PHONE, SSN, CREDIT_CARD, PASSPORT |
| `embed_and_store` | OpenAI `text-embedding-3-small` + ChromaDB | Recursive chunk → embed → upsert |
| `store_metadata` | AWS DynamoDB | Persists all enriched metadata |

**Failure handling:** if `extract_text` fails, the graph routes directly to `store_metadata` which writes a `failed` record — no subsequent nodes run on empty state.

---

## AWS Infrastructure (Terraform)

| Resource | Purpose |
|----------|---------|
| S3 bucket | Document upload target (versioned, encrypted, no public access) |
| SQS queue | Decouples S3 events from pipeline workers (3-retry DLQ) |
| DynamoDB table | Metadata store with `document_type` GSI for filtering |
| IAM role | Least-privilege worker permissions (S3 read, SQS consume, DynamoDB write) |

---

## Project Structure

```
src/
├── config.py                   — Pydantic settings (env-driven)
├── pipeline/
│   ├── state.py                — DocumentState TypedDict
│   ├── nodes.py                — Six @traceable pipeline nodes
│   └── graph.py                — LangGraph StateGraph + conditional routing
├── models/
│   ├── classifier.py           — HuggingFace zero-shot classifier
│   ├── ner.py                  — HuggingFace BERT NER with sliding window
│   └── pii_detector.py        — Regex-based PII detection + redaction
├── aws/
│   ├── s3.py                   — S3 download/upload/presign
│   ├── sqs.py                  — Long-polling SQS consumer
│   └── dynamodb.py             — DynamoDB metadata store
├── extractors/
│   ├── pdf.py                  — pypdf text extraction
│   └── docx.py                 — python-docx extraction with table support
├── embeddings/
│   └── embedder.py             — Chunk + OpenAI embed + ChromaDB upsert
└── api/
    ├── routes.py               — FastAPI endpoints
    └── schemas.py              — Pydantic request/response models
workers/
└── sqs_worker.py              — Blocking SQS poll loop
infra/
└── terraform/
    ├── main.tf                 — S3, SQS, DynamoDB, IAM
    └── variables.tf
tests/
└── test_pipeline.py           — Unit tests (moto for AWS mocking)
```

---

## Requirements

- Python 3.11+
- OpenAI API key (embeddings)
- LangSmith API key (tracing — optional but recommended)
- AWS credentials (or LocalStack for local development)
- Docker (for `docker-compose` local stack)
