"""Named entity extraction using dslim/bert-base-NER."""

import logging
from functools import cached_property

from transformers import pipeline

from ..config import get_settings
from ..pipeline.state import Entity

logger = logging.getLogger(__name__)


class NERExtractor:
    def __init__(self) -> None:
        self._model_name = get_settings().hf_ner_model
        logger.info("Loading NER model: %s", self._model_name)

    @cached_property
    def _pipeline(self):
        return pipeline(
            "ner",
            model=self._model_name,
            aggregation_strategy="simple",
            device=-1,
        )

    def extract(self, text: str) -> list[Entity]:
        """Extract named entities from text. Returns list of Entity dicts."""
        if not text.strip():
            return []

        # The model has a 512-token limit; process in windows with overlap
        results: list[Entity] = []
        window = 400  # chars (conservative — ~300 tokens)
        stride = 350

        for start in range(0, len(text), stride):
            chunk = text[start : start + window]
            if not chunk.strip():
                continue
            raw = self._pipeline(chunk)
            for item in raw:
                results.append(
                    Entity(
                        text=item["word"],
                        label=item["entity_group"],
                        start=start + item["start"],
                        end=start + item["end"],
                        score=round(item["score"], 4),
                    )
                )

        # Deduplicate by (text, label) keeping highest score
        seen: dict[tuple[str, str], Entity] = {}
        for e in results:
            key = (e["text"].lower(), e["label"])
            if key not in seen or e["score"] > seen[key]["score"]:
                seen[key] = e

        return list(seen.values())
