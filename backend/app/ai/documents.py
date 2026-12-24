"""PDF text extraction, line numbering and section splitting. Plain rules, no LLM.

Stored format (documents.text): one line per row, pages separated by a form
feed, heading lines prefixed with "## ". Every non-empty line gets a number,
which is what the LLM cites and what the server quotes back verbatim.
"""

import io
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import lru_cache

HEADING = "## "
PAGE_BREAK = "\f"
BULLETS = str.maketrans({"\uf0b7": "•", "\uf0a7": "•", "\uf076": "•", "\u2756": "•", "\u2219": "•",
                         "\u25cf": "•", "\u25aa": "•", "\u25e6": "•", "\u2023": "•", "\uf0d8": "•"})
BOLD = re.compile(r"bold|semibold|black|heavy|demi", re.I)
SMALL_WORDS = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with"}


class DocumentError(Exception):
    pass


@dataclass
class RawLine:
    text: str
    page: int
    bold: bool = False
    size: float = 0.0


def _clean(text: str) -> str:
    text = text.translate(BULLETS).replace("\u00a0", " ")
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_pdfplumber(content: bytes) -> tuple[list[RawLine], int]:
    import pdfplumber

    lines: list[RawLine] = []
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        pages = len(pdf.pages)
        for pno, page in enumerate(pdf.pages):
            for ln in page.extract_text_lines(x_tolerance=1.5, return_chars=True):
                chars = [c for c in ln.get("chars", []) if c.get("text", "").strip()]
                text = _clean(ln.get("text", ""))
                if not text or not chars:
                    continue
                bold_share = sum(1 for c in chars if BOLD.search(c.get("fontname", ""))) / len(chars)
                sizes = sorted(round(c.get("size", 0), 1) for c in chars)
                lines.append(RawLine(text, pno, bold_share >= 0.8, sizes[len(sizes) // 2]))
    return lines, pages


def _extract_pypdf(content: bytes) -> tuple[list[RawLine], int]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))
    lines = []
    for pno, page in enumerate(reader.pages):
        for raw in (page.extract_text() or "").splitlines():
            text = _clean(raw)
            if text:
                lines.append(RawLine(text, pno))
    return lines, len(reader.pages)


def _drop_repeated_headers(lines: list[RawLine], pages: int) -> list[RawLine]:
    """Remove running headers/footers: short lines that recur on most pages."""
    if pages < 2:
        return lines
    seen = defaultdict(set)
    for ln in lines:
        seen[re.sub(r"\d+", "#", ln.text.lower())].add(ln.page)
    repeated = {k for k, pgs in seen.items() if len(pgs) >= 2 and len(pgs) >= pages / 2 and len(k) < 100}
    return [ln for ln in lines if re.sub(r"\d+", "#", ln.text.lower()) not in repeated]


def _looks_like_heading_text(text: str) -> bool:
    if re.match(r"^(\d+(\.\d+)*\.?|[IVXLC]+\.|[A-Z]\.)\s+[A-Za-z]", text) and len(text.split()) <= 10:
        return True
    words = text.split()
    if len(words) > 8:
        return False
    letters = [c for c in text if c.isalpha()]
    if letters and all(c.isupper() for c in letters) and len(letters) >= 3:
        return True
    return text[0].isupper() and all(w[0].isupper() or w.lower() in SMALL_WORDS or not w[0].isalpha()
                                     for w in words)


def _is_heading_candidate(text: str) -> bool:
    return (3 <= len(text) <= 80 and not text.endswith((".", ",", ";", ":")) and not text.startswith(("(", "•", "-"))
            and any(c.isalpha() for c in text))


def mark_headings(lines: list[RawLine]) -> list[bool]:
    if not lines:
        return []
    body_size = Counter(ln.size for ln in lines).most_common(1)[0][0]
    by_font = [_is_heading_candidate(ln.text) and (ln.bold or ln.size >= body_size + 1.5) for ln in lines]
    # If fonts tell us nothing (or mark almost everything), fall back to the text heuristic.
    if 0 < sum(by_font) < len(lines) * 0.5:
        return by_font
    return [_is_heading_candidate(ln.text) and _looks_like_heading_text(ln.text) for ln in lines]


def pdf_to_stored_text(content: bytes) -> tuple[str, int]:
    if not content.startswith(b"%PDF"):
        raise DocumentError("This file is not a PDF.")
    try:
        lines, pages = _extract_pdfplumber(content)
    except Exception:
        try:
            lines, pages = _extract_pypdf(content)
        except Exception as e:
            raise DocumentError(f"The PDF could not be read ({type(e).__name__}).") from None
    lines = _drop_repeated_headers(lines, pages)
    if sum(len(ln.text) for ln in lines) < 40:
        raise DocumentError("No text could be read from this PDF. It may be scanned images; "
                            "upload a PDF with selectable text.")
    heads = mark_headings(lines)
    out, page = [], 0
    for ln, is_head in zip(lines, heads):
        if ln.page != page:
            out.append(PAGE_BREAK)
            page = ln.page
        out.append((HEADING if is_head else "") + ln.text)
    return "\n".join(out), pages


@dataclass
class Line:
    n: int
    text: str
    heading: bool = False
    page: int = 1


@dataclass
class Section:
    id: str
    title: str
    heading_line: int | None
    lines: list[Line] = field(default_factory=list)

    @property
    def line_numbers(self) -> set[int]:
        return {ln.n for ln in self.lines}


def numbered_lines(stored: str) -> list[Line]:
    out, n, page = [], 0, 1
    for raw in stored.split("\n"):
        if raw == PAGE_BREAK:
            page += 1
            continue
        if not raw.strip():
            continue
        n += 1
        heading = raw.startswith(HEADING)
        out.append(Line(n, raw[len(HEADING):] if heading else raw, heading, page))
    return out


@lru_cache(maxsize=32)
def sections(stored: str) -> tuple[Section, ...]:
    """Split by headings. A heading with no text under it (e.g. the title) is skipped."""
    result: list[Section] = []
    current = Section("S0", "Introduction", None)
    for ln in numbered_lines(stored):
        if ln.heading:
            if current.lines:
                result.append(current)
            current = Section("", ln.text, ln.n)
        else:
            current.lines.append(ln)
    if current.lines:
        result.append(current)
    for i, s in enumerate(result, start=1):
        s.id = f"S{i}"
    return tuple(result)


def render_policy_for_prompt(stored: str) -> str:
    parts = []
    for s in sections(stored):
        parts.append(f"[{s.id}] {s.title}")
        parts.extend(f"  L{ln.n}: {ln.text}" for ln in s.lines)
    return "\n".join(parts)


def render_numbered(stored: str) -> str:
    return "\n".join(f"L{ln.n}: {ln.text}" for ln in numbered_lines(stored))
