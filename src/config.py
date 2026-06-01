import os
from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # OpenAI
    openai_api_key: str
    openai_model: str = "gpt-4o-mini"
    embedding_model: str = "text-embedding-3-small"

    # LangSmith
    langchain_tracing_v2: bool = True
    langchain_endpoint: str = "https://api.smith.langchain.com"
    langchain_api_key: Optional[str] = None
    langchain_project: str = "document-intelligence-pipeline"

    # AWS
    aws_region: str = "us-east-1"
    aws_access_key_id: Optional[str] = None
    aws_secret_access_key: Optional[str] = None
    s3_bucket: str = "doc-intelligence-uploads"
    sqs_queue_url: str = ""
    dynamodb_table: str = "doc-intelligence-metadata"

    # HuggingFace models
    hf_ner_model: str = "dslim/bert-base-NER"
    hf_classifier_model: str = "facebook/bart-large-mnli"
    hf_pii_model: str = "iiiorg/piiranha-v0-detect-personal-data"

    # Processing
    chunk_size: int = 512
    chunk_overlap: int = 64
    retrieval_k: int = 5
    retrieval_score_threshold: float = 0.3
    chroma_persist_dir: str = "./data/chroma"

    # API
    port: int = 8000
    log_level: str = "INFO"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"

    def apply_langsmith_env(self) -> None:
        """Push LangSmith config into environment so LangChain auto-picks it up."""
        os.environ["LANGCHAIN_TRACING_V2"] = str(self.langchain_tracing_v2).lower()
        os.environ["LANGCHAIN_ENDPOINT"] = self.langchain_endpoint
        os.environ["LANGCHAIN_PROJECT"] = self.langchain_project
        if self.langchain_api_key:
            os.environ["LANGCHAIN_API_KEY"] = self.langchain_api_key


@lru_cache
def get_settings() -> Settings:
    return Settings()
