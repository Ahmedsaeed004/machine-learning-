"""
ingest.py
Turns PDF / TXT / Markdown files into a list of pages: {"doc": name, "page": n, "text": str}

Only pypdf is needed. No OCR, no external services.
"""
from __future__ import annotations

import io
import os
import re
import unicodedata
from typing import Dict, List

try:
    from pypdf import PdfReader
except Exception:  # pragma: no cover
    PdfReader = None


MIN_PAGE_CHARS = 20


_HEADING_RE = re.compile(r"^\s*(\d+\.|[-•*]|#)")
_ENDS_SENT = re.compile(r"[.!?:؟;؛،,\-]$|\b(and|or|of|the|to|in|for|with)$", re.I)


def _join_wrapped(text: str) -> str:
    """Re-join lines that were only wrapped by the PDF layout, keep real breaks."""
    out: List[str] = []
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            if out and out[-1] != "":
                out.append("")
            continue
        if (out and out[-1] and not _ENDS_SENT.search(out[-1])
                and not _HEADING_RE.match(line)
                and len(out[-1]) >= 45):
            out[-1] = f"{out[-1]} {line}"
        else:
            out.append(line)
    return "\n".join(out).strip()


def clean_text(text: str) -> str:
    """Normalise extracted text: fix ligatures, kill control chars, tidy spacing."""
    if not text:
        return ""
    # NFKC turns Arabic presentation forms (ﻻ ﻣﺤ etc.) back into normal letters
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\u00ad", "")          # soft hyphen
    text = text.replace("\uf0b7", "- ")         # private-use bullet from some PDFs
    text = text.replace("\uf0a7", "- ")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text)
    # de-hyphenate words broken across lines (English)
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    # collapse runs of spaces but keep paragraph breaks
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return _join_wrapped(text)


def _page_dict(doc: str, page: int, text: str) -> Dict:
    text = clean_text(text)
    return {
        "doc": doc,
        "page": page,
        "text": text,
        "empty": len(text) < MIN_PAGE_CHARS,
    }


def extract_pages_from_bytes(name: str, data: bytes) -> List[Dict]:
    """Extract pages from an uploaded file (bytes)."""
    lower = name.lower()
    if lower.endswith((".txt", ".md")):
        return [_page_dict(name, 1, data.decode("utf-8", errors="replace"))]
    if PdfReader is None:
        raise RuntimeError("pypdf is not installed. Run: pip install -r requirements.txt")
    reader = PdfReader(io.BytesIO(data))
    pages = []
    for i, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        pages.append(_page_dict(name, i, text))
    return pages


def extract_pages(path: str) -> List[Dict]:
    """Extract pages from a file on disk."""
    with open(path, "rb") as fh:
        data = fh.read()
    return extract_pages_from_bytes(os.path.basename(path), data)


def folder_pages(folder: str) -> List[Dict]:
    """Extract every PDF/TXT/MD in a folder (non-recursive), sorted by name."""
    if not os.path.isdir(folder):
        return []
    pages: List[Dict] = []
    for name in sorted(os.listdir(folder)):
        if name.lower().endswith((".pdf", ".txt", ".md")):
            try:
                pages.extend(extract_pages(os.path.join(folder, name)))
            except Exception as exc:  # a broken file must not kill the app
                pages.append({"doc": name, "page": 1, "text": "", "empty": True,
                              "error": str(exc)})
    return pages


if __name__ == "__main__":
    import sys
    target = sys.argv[1] if len(sys.argv) > 1 else "sample_docs"
    if os.path.isdir(target):
        pgs = folder_pages(target)
    else:
        pgs = extract_pages(target)
    for p in pgs:
        head = p["text"][:120].replace("\n", " | ")
        print(f"{p['doc']} p{p['page']}: {len(p['text'])} chars  {head}")
    print(f"\n{len(pgs)} pages total")
