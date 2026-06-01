"""Zero-shot document type classifier using facebook/bart-large-mnli."""

import logging
from functools import cached_property

from transformers import pipeline

from ..config import get_settings

logger = logging.getLogger(__name__)

DOCUMENT_LABELS = [
    "contract",
    "invoice",
    "financial report",
    "email",
    "policy document",
    "technical report",
    "legal filing",
    "meeting notes",
    "press release",
    "other",
]

# Map multi-word labels back to short canonical names
_LABEL_MAP = {
    "contract": "contract",
    "invoice": "invoice",
    "financial report": "report",
    "email": "email",
    "policy document": "policy",
    "technical report": "report",
    "legal filing": "legal",
    "meeting notes": "notes",
    "press release": "press_release",
    "other": "other",
}


class DocumentClassifier:
    def __init__(self) -> None:
        self._model_name = get_settings().hf_classifier_model
        logger.info("Loading classifier model: %s", self._model_name)

    @cached_property
    def _pipeline(self):
        return pipeline(
            "zero-shot-classification",
            model=self._model_name,
            device=-1,  # CPU; set to 0 for GPU
        )

    def classify(self, text: str) -> tuple[str, dict[str, float]]:
        """Return (document_type, {label: score}) for the given text sample."""
        result = self._pipeline(text, candidate_labels=DOCUMENT_LABELS, multi_label=False)

        scores: dict[str, float] = {
            _LABEL_MAP[label]: round(score, 4)
            for label, score in zip(result["labels"], result["scores"])
        }
        top_label = _LABEL_MAP[result["labels"][0]]
        return top_label, scores
