import io
import logging

from docx import Document

logger = logging.getLogger(__name__)


class DocxExtractor:
    def extract(self, file_obj: io.BytesIO) -> tuple[str, int]:
        """Extract full text from a DOCX. Page count is estimated (1 per 500 words)."""
        doc = Document(file_obj)
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        # Include table cell text
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    if cell.text.strip():
                        paragraphs.append(cell.text.strip())
        text = "\n\n".join(paragraphs)
        estimated_pages = max(1, len(text.split()) // 500)
        return text, estimated_pages
