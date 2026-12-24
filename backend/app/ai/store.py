import hashlib
import re
from pathlib import Path

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.ai.documents import pdf_to_stored_text
from app.models import Document, DocumentKind

MAX_PDF_BYTES = 10 * 1024 * 1024


def title_from_filename(filename: str) -> str:
    words = re.sub(r"[_\-]+", " ", Path(filename).stem).split()
    small = {"of", "and", "the", "for", "to", "in", "a", "an", "on"}
    titled = [w.lower() if i and w.lower() in small else w[:1].upper() + w[1:] for i, w in enumerate(words)]
    return " ".join(titled) or "Untitled"


def add_document(db: Session, kind: str, filename: str, content: bytes, title: str | None = None,
                 uploaded_by: int | None = None) -> Document:
    """Extract text and store the PDF. A new policy or JD replaces the active one;
    resumes accumulate. Raises DocumentError for unreadable files."""
    text, pages = pdf_to_stored_text(content)
    if kind in (DocumentKind.POLICY, DocumentKind.JD):
        db.execute(update(Document).where(Document.kind == kind, Document.is_active).values(is_active=False))
    doc = Document(kind=kind, title=(title or title_from_filename(filename))[:200], filename=filename[:255],
                   content=content, sha256=hashlib.sha256(content).hexdigest(), text=text, page_count=pages,
                   is_active=True, uploaded_by=uploaded_by)
    db.add(doc)
    db.flush()
    return doc
