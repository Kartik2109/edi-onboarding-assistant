"""Step 1: turn an uploaded spec (PDF or text) into plain text."""
from __future__ import annotations

import io

MAX_CHARS = 400_000  # ~100k tokens; bigger guides need chunking (see README)


class ExtractionError(ValueError):
    pass


def extract_text(data: bytes, filename: str = "") -> str:
    name = filename.lower()
    if name.endswith(".pdf") or data[:5] == b"%PDF-":
        text = _from_pdf(data)
    else:
        text = data.decode("utf-8", errors="replace")
    text = text.strip()
    if not text:
        raise ExtractionError("No extractable text. If this is a scanned PDF it needs OCR first.")
    if len(text) > MAX_CHARS:
        raise ExtractionError(
            f"Spec is {len(text):,} characters (limit {MAX_CHARS:,}). Split it by section and analyze each part."
        )
    return text


def _from_pdf(data: bytes) -> str:
    from pypdf import PdfReader  # lazy import

    try:
        reader = PdfReader(io.BytesIO(data))
        pages = []
        for n, page in enumerate(reader.pages, start=1):
            pages.append(f"--- page {n} ---\n{page.extract_text() or ''}")
    except Exception as exc:  # pypdf raises many different errors
        raise ExtractionError(f"Could not read PDF: {exc}") from exc
    return "\n\n".join(pages)
