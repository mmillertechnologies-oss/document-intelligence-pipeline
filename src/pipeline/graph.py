"""LangGraph StateGraph definition for the document intelligence pipeline."""

from langgraph.graph import END, StateGraph

from .nodes import (
    classify_document_node,
    detect_pii_node,
    embed_and_store_node,
    extract_entities_node,
    extract_text_node,
    store_metadata_node,
)
from .state import DocumentState


def _should_continue(state: DocumentState) -> str:
    """Route to END if extraction failed so subsequent nodes don't run on empty text."""
    if state.get("status") == "failed":
        return "store_metadata"  # Still write metadata to DynamoDB (marks as failed)
    return "classify"


def build_pipeline() -> StateGraph:
    graph = StateGraph(DocumentState)

    # Register nodes
    graph.add_node("extract", extract_text_node)
    graph.add_node("classify", classify_document_node)
    graph.add_node("extract_entities", extract_entities_node)
    graph.add_node("detect_pii", detect_pii_node)
    graph.add_node("embed", embed_and_store_node)
    graph.add_node("store_metadata", store_metadata_node)

    # Entry point
    graph.set_entry_point("extract")

    # Conditional edge: if extraction fails, skip to final metadata write
    graph.add_conditional_edges(
        "extract",
        _should_continue,
        {"classify": "classify", "store_metadata": "store_metadata"},
    )

    # Happy path: extract → classify → NER → PII → embed → store
    graph.add_edge("classify", "extract_entities")
    graph.add_edge("extract_entities", "detect_pii")
    graph.add_edge("detect_pii", "embed")
    graph.add_edge("embed", "store_metadata")
    graph.add_edge("store_metadata", END)

    return graph.compile()


# Module-level compiled graph — imported by API and worker
pipeline = build_pipeline()
