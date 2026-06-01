import io
import logging

from pypdf import PdfReader

logger = logging.getLogger(__name__)


class PdfExtractor:
    def extract(self, file_obj: io.BytesIO) -> tuple[str, int]:
        """Extract full text and page count from a PDF file object."""
        reader = PdfReader(file_obj)
        pages = len(reader.pages)
        parts: list[str] = []
        for i, page in enumerate(reader.pages):
            try:
                text = page.extract_text() or ""
                parts.append(text)
            except Exception as e:
                logger.warning("Failed to extract page %d: %s", i, e)
        return "\n\n".join(parts), pages
