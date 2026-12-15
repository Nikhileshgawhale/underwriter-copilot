"""
Text extraction for every document format the review accepts, with OCR for
scanned material.

    .docx                         paragraphs + table cells (python-docx)
    .pdf                          embedded text layer per page (PyMuPDF); any page
                                  with too little text is rendered and OCR'd
    .png .jpg .jpeg .tif .tiff .bmp   OCR (Tesseract)
    .txt .md                      read as-is

OCR runs locally with Tesseract (open source, no cloud call). Install the
`tesseract` binary (the Docker image already includes it) or point
TESSERACT_CMD at it. Every extraction returns how the text was obtained and,
for OCR, Tesseract's mean word confidence, so the UI can tell the underwriter
when a finding rests on OCR'd text.
"""
from __future__ import annotations

import io
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
TEXT_EXTS = {".txt", ".md"}
SUPPORTED_EXTS = {".docx", ".pdf", ".xlsx", ".csv"} | IMAGE_EXTS | TEXT_EXTS

# A PDF page with fewer extractable characters than this is treated as scanned.
MIN_TEXT_CHARS_PER_PAGE = int(os.getenv("OCR_MIN_TEXT_CHARS", "40"))
OCR_DPI = int(os.getenv("OCR_DPI", "300"))
OCR_LANG = os.getenv("OCR_LANG", "eng")


class OCRUnavailable(RuntimeError):
    """Raised when a document needs OCR but Tesseract is not installed."""


@dataclass
class ExtractedText:
    text: str
    method: str                              # "docx" | "text" | "pdf-text" | "ocr" | "pdf-mixed"
    pages: int = 1
    ocr_pages: List[int] = field(default_factory=list)   # 1-based page numbers that were OCR'd
    ocr_confidence: Optional[float] = None   # mean word confidence 0–1 across OCR'd pages

    def summary(self) -> dict:
        return {
            "method": self.method,
            "pages": self.pages,
            "ocr_pages": self.ocr_pages,
            "ocr_confidence": None if self.ocr_confidence is None else round(self.ocr_confidence, 2),
            "characters": len(self.text),
        }


# ─────────────────────────────────────────────────────────────────────────────
# Tesseract
# ─────────────────────────────────────────────────────────────────────────────

def _configure_tesseract():
    import pytesseract

    cmd = os.getenv("TESSERACT_CMD")
    if not cmd and not shutil.which("tesseract"):
        default_win = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
        if default_win.exists():
            cmd = str(default_win)
    if cmd:
        pytesseract.pytesseract.tesseract_cmd = cmd
    return pytesseract


def tesseract_available() -> bool:
    try:
        _configure_tesseract().get_tesseract_version()
        return True
    except Exception:
        return False


def ocr_image(image) -> tuple[str, Optional[float]]:
    """OCR a PIL image. Returns (text, mean word confidence 0–1)."""
    pytesseract = _configure_tesseract()
    try:
        data = pytesseract.image_to_data(
            image, lang=OCR_LANG, output_type=pytesseract.Output.DICT,
            config="--psm 6",   # assume a uniform block of text: suits policy wordings
        )
    except pytesseract.TesseractNotFoundError as e:
        raise OCRUnavailable(
            "This document is scanned and needs OCR, but Tesseract is not installed. "
            "Install it (https://tesseract-ocr.github.io/tessdoc/Installation.html), "
            "set TESSERACT_CMD, or run the app with Docker, which includes it."
        ) from e

    # Rebuild text line by line from Tesseract's word boxes.
    lines: dict[tuple[int, int, int], List[str]] = {}
    confs: List[float] = []
    for i, word in enumerate(data["text"]):
        if not word.strip():
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append(word)
        conf = float(data["conf"][i])
        if conf >= 0:
            confs.append(conf)
    text = "\n".join(" ".join(words) for _, words in sorted(lines.items()))
    mean_conf = (sum(confs) / len(confs) / 100.0) if confs else None
    return text, mean_conf


# ─────────────────────────────────────────────────────────────────────────────
# Per-format extraction
# ─────────────────────────────────────────────────────────────────────────────

def _extract_docx(path: Path) -> ExtractedText:
    from docx import Document

    doc = Document(path)
    lines = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                lines.append(" | ".join(cells))
    return ExtractedText(text="\n".join(lines), method="docx")


def _extract_pdf(path: Path) -> ExtractedText:
    import pymupdf
    from PIL import Image

    texts: List[str] = []
    ocr_pages: List[int] = []
    confs: List[float] = []
    with pymupdf.open(path) as pdf:
        n = pdf.page_count
        for i, page in enumerate(pdf, start=1):
            layer = page.get_text("text") or ""
            if len(layer.strip()) >= MIN_TEXT_CHARS_PER_PAGE:
                texts.append(layer)
                continue
            # Scanned page: render and OCR.
            pix = page.get_pixmap(dpi=OCR_DPI, colorspace=pymupdf.csGRAY)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            page_text, conf = ocr_image(img)
            texts.append(page_text)
            ocr_pages.append(i)
            if conf is not None:
                confs.append(conf)

    if not ocr_pages:
        method = "pdf-text"
    elif len(ocr_pages) == n:
        method = "ocr"
    else:
        method = "pdf-mixed"
    return ExtractedText(
        text="\n".join(texts), method=method, pages=n, ocr_pages=ocr_pages,
        ocr_confidence=(sum(confs) / len(confs)) if confs else None,
    )


def _extract_image(path: Path) -> ExtractedText:
    from PIL import Image, ImageOps

    with Image.open(path) as img:
        frames = []
        try:
            while True:                      # multi-page TIFF
                frames.append(ImageOps.grayscale(img.copy()))
                img.seek(img.tell() + 1)
        except EOFError:
            pass
    texts, confs = [], []
    for frame in frames:
        t, c = ocr_image(frame)
        texts.append(t)
        if c is not None:
            confs.append(c)
    return ExtractedText(
        text="\n".join(texts), method="ocr", pages=len(frames),
        ocr_pages=list(range(1, len(frames) + 1)),
        ocr_confidence=(sum(confs) / len(confs)) if confs else None,
    )


_cache: dict[tuple[str, float, int], ExtractedText] = {}


def extract_text(path: Path | str) -> ExtractedText:
    """Extract text from a wording, endorsement, schedule or prior approval.
    Results are cached per file (path, mtime, size) so a scan is OCR'd once."""
    path = Path(path)
    st = path.stat()
    key = (str(path.resolve()), st.st_mtime, st.st_size)
    if key not in _cache:
        _cache[key] = _extract(path)
    return _cache[key]


def _extract(path: Path) -> ExtractedText:
    ext = path.suffix.lower()
    if ext == ".docx":
        return _extract_docx(path)
    if ext == ".pdf":
        return _extract_pdf(path)
    if ext in IMAGE_EXTS:
        return _extract_image(path)
    if ext in TEXT_EXTS:
        return ExtractedText(text=path.read_text(encoding="utf-8", errors="replace"), method="text")
    raise ValueError(
        f"Unsupported file type '{ext}'. Use DOCX, PDF (text or scanned), an image "
        f"({', '.join(sorted(IMAGE_EXTS))}) or TXT."
    )
