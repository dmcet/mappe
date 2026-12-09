"""PDF CVs: what is accepted, and whether Claude's Markdown says what the PDF says.

Everything later trusts the Markdown, so a transcription error would become a "fact".
Python can't judge the structure, but it can compare the content with the PDF's own text
layer: every number, email address and link of the Markdown must be in the PDF, and most
of the PDF's words must be in the Markdown. Differences are warnings for the user, who
checks the Markdown next to the PDF before the CV is parsed. A scanned PDF has no text
layer; then the comparison isn't possible and the user is told so.
"""

from __future__ import annotations

import io
import re

from pypdf import PdfReader
from pypdf.errors import PyPdfError

MIN_CHARS_PER_PAGE = 100  # less: a scan (or an empty page)
MIN_WORD_COVERAGE = 0.9
SHOWN = 8  # examples per warning

_NUMBER = re.compile(r"\d{2,}")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_HOST = re.compile(r"(?:https?://|www\.)([\w-]+(?:\.[\w-]+)+)", re.I)
_WORD = re.compile(r"[^\W\d_]{4,}")


class PdfRejected(ValueError):
    """The upload is not a PDF Mappe accepts; the message is shown to the user."""


def read_pdf(data: bytes, max_mb: float, max_pages: int) -> tuple[str, int]:
    """The PDF's text layer and page count. Raises :class:`PdfRejected` for anything else."""
    if len(data) > max_mb * 1024 * 1024:
        raise PdfRejected(f"The file is larger than {max_mb:g} MB")
    if not data.lstrip()[:5] == b"%PDF-":
        raise PdfRejected("The file is not a PDF")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise PdfRejected("The PDF is password-protected; remove the protection first")
        pages = len(reader.pages)
        if pages == 0:
            raise PdfRejected("The PDF has no pages")
        if pages > max_pages:
            raise PdfRejected(f"The PDF has {pages} pages; a CV may have up to {max_pages}")
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except PdfRejected:
        raise
    except (PyPdfError, ValueError, KeyError, OSError) as exc:
        raise PdfRejected(f"The PDF can't be read ({type(exc).__name__})") from exc
    return text, pages


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text).casefold()


def _examples(items: list[str]) -> str:
    shown = ", ".join(items[:SHOWN])
    return shown + (f" (+{len(items) - SHOWN} more)" if len(items) > SHOWN else "")


def compare(markdown: str, pdf_text: str, pages: int) -> list[str]:
    """Warnings about content the Markdown has but the PDF doesn't, and the other way round."""
    if len(pdf_text.strip()) < MIN_CHARS_PER_PAGE * pages:
        return [
            "The PDF is a scan (it has no text layer), so the Markdown can't be compared "
            "automatically. Check it carefully against the PDF."
        ]
    warnings = []
    digits, squashed = re.sub(r"\D", "", pdf_text), _squash(pdf_text)
    numbers = [n for n in dict.fromkeys(_NUMBER.findall(markdown)) if n not in digits]
    if numbers:
        warnings.append(f"Numbers that are not in the PDF: {_examples(numbers)}")
    found = _EMAIL.findall(markdown) + _HOST.findall(markdown)
    addresses = [a for a in dict.fromkeys(found) if a.casefold() not in squashed]
    if addresses:
        warnings.append(f"Addresses that are not in the PDF: {_examples(addresses)}")
    words = list(dict.fromkeys(w.casefold() for w in _WORD.findall(pdf_text)))
    have = {w.casefold() for w in _WORD.findall(markdown)}
    missing = [w for w in words if w not in have]
    if words and 1 - len(missing) / len(words) < MIN_WORD_COVERAGE:
        share = round(100 * len(missing) / len(words))
        warnings.append(
            f"About {share}% of the PDF's words are missing in the Markdown, "
            f"e.g. {_examples(missing)}. A section may have been left out."
        )
    return warnings
