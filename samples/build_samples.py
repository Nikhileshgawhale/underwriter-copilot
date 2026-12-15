"""
Generate the synthetic sample submission used by the pipeline.

Every insured, broker, reference and clause in these files is fictional and was
written for this repository. They are shaped like a real Technology PI
submission so the parser, comparator, red-line detector and precedent
retriever all have realistic input.

    python samples/build_samples.py        # writes the .docx / .xlsx files next to this script
                                           # (run from the repo root)

02_broker_wording_SCANNED.pdf is the broker wording as a scanned, image-only
PDF: upload it instead of the DOCX to see the OCR path.
"""
from __future__ import annotations

import random
import textwrap
import sys
from pathlib import Path

import openpyxl
from docx import Document

OUT = Path(__file__).parent
sys.path.insert(0, str(OUT.parent))


def _wording(path: Path, title: str, clauses: list[tuple[str, str, list[str]]]) -> None:
    """Write a wording as numbered clauses: '<n>. <TITLE>' followed by body paragraphs."""
    doc = Document()
    doc.add_heading(title, level=1)
    for num, heading, body in clauses:
        doc.add_paragraph(f"{num}. {heading}")
        for para in body:
            doc.add_paragraph(para)
    doc.save(path)


def schedule() -> None:
    doc = Document()
    doc.add_heading("Submission Schedule", level=1)
    rows = [
        ("Insured", "BrightWave Digital Solutions Ltd"),
        ("Broker", "Fictional Broking Partners LLP"),
        ("Broker Reference", "AF-UK-PI-44291"),
        ("Business Description", "Software development, cloud integration and managed IT services"),
        ("Period of Insurance", "01 July 2026 to 30 June 2027"),
        ("Limit of Indemnity", "GBP 5,000,000 any one claim and in the aggregate"),
        ("Excess", "GBP 25,000 each and every claim"),
        ("Annual Revenue", "GBP 38,000,000"),
        ("Territory", "As per wording"),
    ]
    table = doc.add_table(rows=0, cols=2)
    for k, v in rows:
        cells = table.add_row().cells
        cells[0].text, cells[1].text = k, v
    doc.save(OUT / "01_schedule.docx")


def broker_wording() -> None:
    _wording(OUT / "02_broker_wording.docx", "Broker Base Wording — Technology Professional Indemnity", [
        ("1", "INSURING CLAUSE", [
            "The Insurer will indemnify the Insured against loss arising from any Claim first made against "
            "the Insured during the Period of Insurance in respect of any civil liability incurred in the "
            "conduct of the Professional Business.",
        ]),
        ("2", "DEFINITIONS", [
            "Insured means the Named Insured and any past, present or future subsidiary, associated company, "
            "joint venture, or other entity over which the Named Insured exercises management control.",
            "Professional Business means software development, systems integration and IT consultancy.",
        ]),
        ("3", "DEFENCE COSTS", [
            "Defence Costs shall be payable by the Insurer in addition to the Limit of Indemnity and shall be "
            "advanced on an ongoing basis.",
        ]),
        ("4", "CONTRACTUAL LIABILITY", [
            "The Insurer shall cover liability assumed by the Insured under any written contract, provided such "
            "contract was entered into in the ordinary course of the Insured's business.",
        ]),
        ("5", "EXCESS", [
            "The Insured shall bear the Excess stated in the Schedule in respect of each and every Claim.",
        ]),
        ("7", "TERRITORY AND JURISDICTION", [
            "This Policy applies to Claims brought anywhere in the world and in any court, tribunal or forum of "
            "competent jurisdiction.",
        ]),
        ("9", "NOTIFICATION", [
            "The Insured shall notify the Insurer of any Claim as soon as reasonably practicable and in any event "
            "no later than ninety (90) days after expiry of the Period of Insurance.",
        ]),
    ])


def endorsement_acquired() -> None:
    _wording(OUT / "03_endorsement_acquired_entities.docx", "Endorsement 01 — Acquired Entities", [
        ("6", "PRIOR ACTS FOR ACQUIRED ENTITIES", [
            "Any entity acquired or created by the Named Insured during the Period of Insurance whose revenue "
            "does not exceed 35% of the Named Insured's consolidated revenue shall automatically be an Insured, "
            "provided notice is given within 120 days. In respect of such entity this Policy shall respond to "
            "Claims arising from acts occurring before the date of acquisition, creation or formation.",
        ]),
    ])


def endorsement_cyber() -> None:
    _wording(OUT / "04_endorsement_cyber_media.docx", "Endorsement 04 — Cyber and Media", [
        ("8", "NETWORK SECURITY, PRIVACY AND MEDIA LIABILITY", [
            "This Policy automatically includes cover for any Claim arising out of: (a) unauthorised access to "
            "systems; (b) privacy breach or failure to protect personal data; (c) ransomware or extortion; and "
            "(d) defamation or infringement in digital content, together with any related regulatory "
            "investigation, fine or penalty where insurable by law.",
        ]),
    ])


def standard_wording() -> None:
    _wording(OUT / "05_standard_wording.docx", "Insurer Standard Wording — UK Technology PI", [
        ("1", "INSURING CLAUSE", [
            "The Insurer will indemnify the Insured against loss arising from any Claim first made against "
            "the Insured during the Period of Insurance in respect of any civil liability incurred in the "
            "conduct of the Professional Business.",
        ]),
        ("2", "DEFINITIONS", [
            "2.1 Insured",
            "Insured means:",
            "(a) the Named Insured; and",
            "(b) any subsidiary entity wholly owned by the Named Insured at inception and specifically declared "
            "to the Insurer.",
        ]),
        ("3", "DEFENCE COSTS", [
            "Defence Costs form part of and not in addition to the Limit of Indemnity.",
        ]),
        ("4", "CONTRACTUAL LIABILITY", [
            "This Policy does not cover liability assumed under contract unless such liability would have "
            "attached to the Insured in the absence of such contract.",
        ]),
        ("5", "EXCESS", [
            "The Insured shall bear the Excess stated in the Schedule in respect of each and every Claim.",
        ]),
        ("6", "ACQUIRED ENTITIES", [
            "Cover for any acquired or newly created entity shall apply only if specifically endorsed by the "
            "Insurer. No cover shall apply for acts occurring before the date such entity became part of the "
            "Insured group.",
        ]),
        ("7", "TERRITORY AND JURISDICTION", [
            "Coverage applies to Claims brought in the United Kingdom and European Union only unless otherwise "
            "expressly agreed in the Schedule. No United States or Canada exposure is covered unless "
            "specifically endorsed.",
        ]),
        ("8", "CYBER, PRIVACY AND MEDIA", [
            "This Policy does not provide cover for Network Security Event, Privacy Breach, ransomware, digital "
            "content, media liability or related regulatory matters unless a separate module or endorsement is "
            "specifically underwritten and attached.",
        ]),
        ("9", "NOTIFICATION", [
            "The Insured must notify the Insurer as soon as practicable and in any event within the Period of "
            "Insurance, save that Claims first made in the final 30 days of the Period may be notified within "
            "30 days after expiry.",
        ]),
    ])


def red_lines() -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Red Lines"
    ws.append(["RedLineID", "Category", "Narrative Statement", "Region", "Line of Business"])
    for row in [
        ("RL-01", "Definition of Insured",
         "We will not accept a definition of Insured that extends to associated companies, joint ventures or "
         "other entities not wholly owned by the Named Insured.", "UK", "Technology PI"),
        ("RL-02", "Acquired Entities",
         "Cover for acquired entities must never automatically extend to acts committed before acquisition.",
         "UK", "Technology PI"),
        ("RL-03", "Limit of Indemnity",
         "Defence costs must erode the limit. Costs in addition to the limit are not acceptable.",
         "UK", "Technology PI"),
        ("RL-04", "Cyber / Media",
         "Cyber, privacy and media exposures must only be covered by a separately underwritten module, never "
         "automatically within the base PI wording.", "UK", "Technology PI"),
        ("RL-05", "Territory",
         "US or Canadian jurisdiction must not be granted without a specific endorsement and referral.",
         "UK", "Technology PI"),
        ("RL-06", "Contractual Liability",
         "We do not cover liability assumed under contract beyond what would attach at law in its absence.",
         "UK", "Technology PI"),
    ]:
        ws.append(row)
    wb.save(OUT / "06_red_lines.xlsx")


def _prior(path: Path, fields: list[tuple[str, str]], clause: str, note: str) -> None:
    doc = Document()
    doc.add_heading("Prior Approval Record", level=1)
    for k, v in fields:
        doc.add_paragraph(f"{k}: {v}")
    doc.add_paragraph("Approved Clause")
    doc.add_paragraph(clause)
    doc.add_paragraph("Underwriting Note")
    doc.add_paragraph(note)
    doc.save(path)


def prior_approvals() -> None:
    _prior(OUT / "07_prior_approval_orion.docx", [
        ("Reference", "ORION-UK-TPI-2024-118"),
        ("Insured", "Orion Analytics Ltd (fictional)"),
        ("Line of Business", "Technology Professional Indemnity"),
        ("Region", "UK"),
        ("Approval Date", "14 March 2024"),
    ],
        "Newly acquired subsidiaries incorporated in the UK or EU whose revenue does not exceed 15% of the "
        "Named Insured's consolidated revenue are automatically included for 60 days from acquisition, "
        "excluding any act committed before the date of acquisition.",
        "Approval is binding for the Orion risk only and must be assessed on its own merits for any other insured.")
    _prior(OUT / "08_prior_approval_helix.docx", [
        ("Reference", "HELIX-UK-DO-2023-041"),
        ("Insured", "Helix Holdings plc (fictional)"),
        ("Line of Business", "Directors & Officers"),
        ("Region", "UK"),
        ("Approval Date", "02 November 2023"),
    ],
        "Defence costs for Insured Persons in fraud proceedings shall be advanced pending final adjudication, "
        "subject to repayment if fraud is established.",
        "D&O-specific concession. Not transferable to other lines of business without separate underwriting review.")


def _font(size: int):
    from PIL import ImageFont
    for name in ("DejaVuSerif.ttf", "times.ttf", "DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def scanned_broker_wording() -> None:
    """The broker wording as an image-only PDF, like a scanned paper copy —
    no text layer, slight skew and speckle — to exercise the OCR path."""
    import pymupdf
    from PIL import Image, ImageDraw, ImageFilter

    from src.ocr import _extract_docx  # reuse the DOCX reader for the source text

    rng = random.Random(7)
    text = _extract_docx(OUT / "02_broker_wording.docx").text
    lines: list[str] = []
    for para in text.splitlines():
        lines += textwrap.wrap(para, 78) or [""]
        lines.append("")

    w, h, margin, lh = 1700, 2200, 130, 46          # ~200 dpi A4-ish page
    font = _font(30)
    pages, y, img, draw = [], margin, None, None
    for line in lines:
        if img is None or y > h - margin:
            if img is not None:
                pages.append(img)
            img = Image.new("L", (w, h), 255)
            draw = ImageDraw.Draw(img)
            y = margin
        draw.text((margin, y), line, fill=25, font=font)
        y += lh
    pages.append(img)

    pdf = pymupdf.open()
    for page_img in pages:
        for _ in range(1800):                        # scanner speckle
            page_img.putpixel((rng.randrange(w), rng.randrange(h)), rng.randrange(120, 230))
        page_img = page_img.rotate(0.6, expand=False, fillcolor=255).filter(ImageFilter.GaussianBlur(0.6))
        out = OUT / "_page.jpg"
        page_img.save(out, quality=60)
        page = pdf.new_page(width=595, height=842)
        page.insert_image(page.rect, filename=str(out))
        out.unlink()
    pdf.save(OUT / "02_broker_wording_SCANNED.pdf")


if __name__ == "__main__":
    schedule()
    broker_wording()
    endorsement_acquired()
    endorsement_cyber()
    standard_wording()
    red_lines()
    prior_approvals()
    scanned_broker_wording()
    print(f"Sample documents written to {OUT}")
