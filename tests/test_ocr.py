"""Text extraction: DOCX, text-layer PDF, scanned PDF and images (OCR)."""
from __future__ import annotations

import pymupdf
import pytest
from PIL import Image, ImageDraw, ImageFont

from src.ocr import extract_text
from tests.conftest import SAMPLES, requires_tesseract

CLAUSE = "3. DEFENCE COSTS\nDefence Costs form part of the Limit of Indemnity."


def _text_image(text: str):
    img = Image.new("L", (1700, 400), 255)
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 40)
    except OSError:
        try:
            font = ImageFont.truetype("arial.ttf", 40)
        except OSError:
            font = ImageFont.load_default(size=40)
    draw.multiline_text((60, 80), text, fill=0, font=font, spacing=24)
    return img


def test_docx():
    r = extract_text(SAMPLES / "02_broker_wording.docx")
    assert r.method == "docx"
    assert "2. DEFINITIONS" in r.text


def test_pdf_text_layer(tmp_path):
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), CLAUSE, fontsize=11)
    path = tmp_path / "wording.pdf"
    pdf.save(path)
    r = extract_text(path)
    assert r.method == "pdf-text"
    assert r.ocr_pages == []
    assert "Defence Costs form part" in r.text


@requires_tesseract
def test_scanned_pdf_is_ocrd(tmp_path):
    img_path = tmp_path / "scan.png"
    _text_image(CLAUSE).save(img_path)
    pdf = pymupdf.open()
    page = pdf.new_page(width=850, height=200)
    page.insert_image(page.rect, filename=str(img_path))     # image only: no text layer
    path = tmp_path / "scanned.pdf"
    pdf.save(path)

    r = extract_text(path)
    assert r.method == "ocr"
    assert r.ocr_pages == [1]
    assert r.ocr_confidence and r.ocr_confidence > 0.6
    assert "defence costs" in r.text.lower()


@requires_tesseract
def test_image_is_ocrd(tmp_path):
    path = tmp_path / "page.png"
    _text_image(CLAUSE).save(path)
    r = extract_text(path)
    assert r.method == "ocr"
    assert "limit of indemnity" in r.text.lower()


def test_unsupported_type(tmp_path):
    p = tmp_path / "x.exe"
    p.write_bytes(b"MZ")
    with pytest.raises(ValueError):
        extract_text(p)
