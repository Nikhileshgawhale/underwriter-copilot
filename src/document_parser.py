"""
Document parsing and clause segmentation.

Handles:
  - .docx, .pdf (text layer or scanned), images and .txt wordings, endorsements,
    schedules and prior approvals — scanned material goes through OCR (src/ocr.py)
  - .xlsx / .csv red-line spreadsheets (or a document with one "RL-xx: ..." per line)
  - Merges endorsements into broker submission (endorsement overrides base)
  - Infers line of business when not stated
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import openpyxl
from docx import Document

from src.ocr import extract_text


# ─────────────────────────────────────────────────────────────────────────────
# Data models
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class Clause:
    clause_id: str          # e.g. "3", "5", "ENDT-04-A"
    title: str
    body: str
    source: str             # "broker_base", "endorsement_01", "standard", etc.
    raw_text: str = ""      # original text before normalisation


@dataclass
class RedLine:
    id: str                 # e.g. "RL-01"
    category: str
    statement: str
    region: str
    lob: str


@dataclass
class PriorApproval:
    reference: str
    insured: str
    lob: str
    region: str
    approval_date: str
    body: str               # full text of the approved clause


@dataclass
class ParsedSubmission:
    schedule: Dict[str, str]
    inferred_lob: str
    broker_clauses: List[Clause]        # base + endorsements merged
    standard_clauses: List[Clause]
    red_lines: List[RedLine]
    prior_approvals: List[PriorApproval]
    # How each input file was read: [{"name", "role", "method", "pages", "ocr_pages", "ocr_confidence", ...}]
    source_documents: List[dict] = field(default_factory=list)


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

_CLAUSE_PATTERN = re.compile(
    r"^(\d+(?:\.\d+)?)\.\s+([A-Z][^\n]{0,80})\n(.+?)(?=\n\d+(?:\.\d+)?\.|\Z)",
    re.DOTALL | re.MULTILINE,
)

def _normalise(text: str) -> str:
    """Collapse whitespace, strip control characters."""
    text = re.sub(r"\r\n|\r", "\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_paragraphs(doc: Document) -> str:
    """Extract all paragraph text from a docx file."""
    lines = []
    for para in doc.paragraphs:
        if para.text.strip():
            lines.append(para.text.strip())
    # Also pull table cell text
    for table in doc.tables:
        for row in table.rows:
            row_cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if row_cells:
                lines.append(" | ".join(row_cells))
    return "\n".join(lines)


def _segment_clauses(raw: str, source: str) -> List[Clause]:
    """
    Split wording text into numbered clauses.
    Falls back to treating each paragraph as a clause if no numbers found.
    """
    clauses: List[Clause] = []

    # Try structured number detection first
    matches = list(_CLAUSE_PATTERN.finditer(raw))
    if matches:
        for m in matches:
            cid   = m.group(1).strip()
            title = m.group(2).strip()
            body  = _normalise(m.group(3))
            clauses.append(Clause(
                clause_id=cid, title=title, body=body,
                source=source, raw_text=m.group(0)
            ))
    else:
        # Endorsement-style: numbered list items (A, 1, 2, …)
        blocks = re.split(r"\n(?=[A-Z]\.|\d+\.)", raw)
        for i, block in enumerate(blocks):
            block = _normalise(block)
            if not block:
                continue
            first_line, _, rest = block.partition("\n")
            clauses.append(Clause(
                clause_id=str(i + 1),
                title=first_line[:80],
                body=rest.strip() or block,
                source=source,
                raw_text=block,
            ))

    return clauses


# ─────────────────────────────────────────────────────────────────────────────
# Schedule parsing
# ─────────────────────────────────────────────────────────────────────────────

def parse_schedule(path: Path) -> Dict[str, str]:
    """Key/value pairs from a schedule: DOCX table rows, or 'Key: Value' /
    'Key | Value' lines in any other format (PDF, scan, text)."""
    path = Path(path)
    schedule: Dict[str, str] = {}
    if path.suffix.lower() == ".docx":
        doc = Document(path)
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells]
                if len(cells) >= 2 and cells[0]:
                    schedule[cells[0]] = cells[1]
        if schedule:
            return schedule
    for line in extract_text(path).text.splitlines():
        m = re.match(r"^\s*([A-Za-z][A-Za-z /&()-]{1,40}?)\s*[:|]\s*(.+?)\s*$", line)
        if m:
            schedule.setdefault(m.group(1).strip(), m.group(2).strip())
    return schedule


def infer_lob(schedule: Dict[str, str], broker_text: str) -> str:
    """
    Infer line of business when the Schedule omits it.
    Uses keyword heuristics; in production this would call an LLM.
    """
    combined = " ".join(schedule.values()) + " " + broker_text
    combined_lower = combined.lower()

    if "directors" in combined_lower or "d&o" in combined_lower:
        return "Directors & Officers"
    if "cyber" in combined_lower and "professional indemnity" not in combined_lower:
        return "Cyber"
    if (
        "technology" in combined_lower
        or "professional indemnity" in combined_lower
        or "tech pi" in combined_lower
        or "software" in combined_lower
    ):
        return "Technology Professional Indemnity"
    return "Unknown — manual review required"


# ─────────────────────────────────────────────────────────────────────────────
# Red lines
# ─────────────────────────────────────────────────────────────────────────────

def _red_lines_from_text(text: str) -> List[RedLine]:
    """One red line per 'RL-01: statement' (or 'RL-01 – statement') line."""
    out: List[RedLine] = []
    for m in re.finditer(r"^\s*(RL[-\s]?\d+)\s*[:.|\-–—]\s*(.+)$", text, re.MULTILINE):
        out.append(RedLine(id=m.group(1).replace(" ", "-"), category="", statement=m.group(2).strip(),
                           region="", lob=""))
    return out


def parse_red_lines(path: Path) -> List[RedLine]:
    """Red lines from .xlsx or .csv (columns RedLineID, Category, Narrative
    Statement, Region, Line of Business), or from any document with one
    'RL-xx: statement' per line."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".csv":
        import csv
        with open(path, newline="", encoding="utf-8-sig") as f:
            rows = [tuple(r) for r in csv.reader(f)]
        return _red_lines_from_rows(rows)
    if ext != ".xlsx":
        red_lines = _red_lines_from_text(extract_text(path).text)
        if not red_lines:
            raise ValueError(f"No red lines found in {path.name}. Use one 'RL-01: statement' per line.")
        return red_lines
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    return _red_lines_from_rows(rows)


def _red_lines_from_rows(rows: list) -> List[RedLine]:
    if not rows:
        return []
    header = [str(c).strip() if c else "" for c in rows[0]]
    red_lines = []
    for row in rows[1:]:
        if not any(row):
            continue
        record = dict(zip(header, row))
        red_lines.append(RedLine(
            id=str(record.get("RedLineID", "")),
            category=str(record.get("Category", "")),
            statement=str(record.get("Narrative Statement", "")),
            region=str(record.get("Region", "")),
            lob=str(record.get("Line of Business", "")),
        ))
    return red_lines


# ─────────────────────────────────────────────────────────────────────────────
# Prior approvals
# ─────────────────────────────────────────────────────────────────────────────

def parse_prior_approval(path: Path) -> PriorApproval:
    normalised = _normalise(extract_text(path).text)

    def _field(label: str) -> str:
        m = re.search(rf"{re.escape(label)}\s*[|:]\s*(.+)", normalised)
        return m.group(1).strip() if m else ""

    return PriorApproval(
        reference=_field("Reference") or Path(path).stem,
        insured=_field("Insured"),
        lob=_field("Line of Business"),
        region=_field("Region"),
        approval_date=_field("Approval Date"),
        body=normalised,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Top-level parser
# ─────────────────────────────────────────────────────────────────────────────

def _read_wording(path: Path, source: str, role: str, report: List[dict]) -> List[Clause]:
    ext = extract_text(path)
    report.append({"name": Path(path).name, "role": role, **ext.summary()})
    return _segment_clauses(_normalise(ext.text), source=source)


def parse_documents(
    *,
    broker: List[Path],
    standard: List[Path],
    red_lines: Path,
    priors: Optional[List[Path]] = None,
    schedule: Optional[Path] = None,
) -> ParsedSubmission:
    """Parse a submission from any mix of supported files.

    broker:    the broker's base wording first, then endorsements (later files are
               appended, so endorsement clauses sit alongside the base wording)
    standard:  the insurer's standard wording(s)
    red_lines: .xlsx / .csv / document of narrative red lines
    priors:    prior approval records (optional)
    schedule:  submission schedule (optional — LOB is inferred if absent)
    """
    report: List[dict] = []

    sched: Dict[str, str] = {}
    if schedule:
        sched = parse_schedule(schedule)
        report.append({"name": Path(schedule).name, "role": "schedule",
                       **extract_text(schedule).summary()})

    broker_clauses: List[Clause] = []
    for i, path in enumerate(broker):
        source = "broker_base" if i == 0 else f"endorsement_{i:02d}"
        broker_clauses += _read_wording(path, source, "broker" if i == 0 else "endorsement", report)

    standard_clauses: List[Clause] = []
    for path in standard:
        standard_clauses += _read_wording(path, "standard", "standard", report)

    rls = parse_red_lines(red_lines)
    report.append({"name": Path(red_lines).name, "role": "red_lines", "method":
                   Path(red_lines).suffix.lower().lstrip(".") or "text", "items": len(rls)})

    prior_approvals: List[PriorApproval] = []
    for path in priors or []:
        prior_approvals.append(parse_prior_approval(path))
        report.append({"name": Path(path).name, "role": "prior_approval",
                       **extract_text(path).summary()})

    if not broker_clauses:
        raise ValueError("No clauses could be read from the broker wording.")
    if not standard_clauses:
        raise ValueError("No clauses could be read from the standard wording.")

    all_broker_text = " ".join(c.body for c in broker_clauses)
    return ParsedSubmission(
        schedule=sched,
        inferred_lob=infer_lob(sched, all_broker_text),
        broker_clauses=broker_clauses,
        standard_clauses=standard_clauses,
        red_lines=rls,
        prior_approvals=prior_approvals,
        source_documents=report,
    )


def parse_all(docs: Dict[str, Path]) -> ParsedSubmission:
    """Parse the fixed document set named in src/config.DOCS."""
    return parse_documents(
        schedule=docs.get("submission_schedule"),
        broker=[docs["broker_base_wording"]]
               + [docs[k] for k in ("endorsement_01", "endorsement_04") if k in docs],
        standard=[docs["standard_wording"]],
        red_lines=docs["red_lines"],
        priors=[docs[k] for k in ("prior_approval_orion", "prior_approval_helix") if k in docs],
    )
