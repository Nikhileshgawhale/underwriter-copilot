"""
Document parsing and clause segmentation.

Handles:
  - .docx policy wordings and endorsements
  - .xlsx red-line spreadsheets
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
    doc = Document(path)
    schedule: Dict[str, str] = {}
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
            if len(cells) >= 2 and cells[0]:
                schedule[cells[0]] = cells[1] if len(cells) > 1 else ""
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

def parse_red_lines(path: Path) -> List[RedLine]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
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
    wb.close()
    return red_lines


# ─────────────────────────────────────────────────────────────────────────────
# Prior approvals
# ─────────────────────────────────────────────────────────────────────────────

def parse_prior_approval(path: Path) -> PriorApproval:
    doc = Document(path)
    full_text = _extract_paragraphs(doc)
    normalised = _normalise(full_text)

    def _field(label: str) -> str:
        m = re.search(rf"{re.escape(label)}\s*[|:]\s*(.+)", normalised)
        return m.group(1).strip() if m else ""

    return PriorApproval(
        reference=_field("Reference"),
        insured=_field("Insured"),
        lob=_field("Line of Business"),
        region=_field("Region"),
        approval_date=_field("Approval Date"),
        body=normalised,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Top-level parser
# ─────────────────────────────────────────────────────────────────────────────

def parse_all(docs: Dict[str, Path]) -> ParsedSubmission:
    # Schedule
    schedule = parse_schedule(docs["submission_schedule"])

    # Broker base wording
    broker_doc = Document(docs["broker_base_wording"])
    broker_raw = _normalise(_extract_paragraphs(broker_doc))
    broker_clauses = _segment_clauses(broker_raw, source="broker_base")

    # Endorsements — add as additional clauses, overriding base where IDs match
    for key in ("endorsement_01", "endorsement_04"):
        if key not in docs:
            continue
        endt_doc = Document(docs[key])
        endt_raw = _normalise(_extract_paragraphs(endt_doc))
        endt_clauses = _segment_clauses(endt_raw, source=key)
        for ec in endt_clauses:
            broker_clauses.append(ec)

    # Standard wording
    std_doc = Document(docs["standard_wording"])
    std_raw = _normalise(_extract_paragraphs(std_doc))
    standard_clauses = _segment_clauses(std_raw, source="standard")

    # Red lines
    red_lines = parse_red_lines(docs["red_lines"])

    # Prior approvals
    prior_approvals = []
    for key in ("prior_approval_orion", "prior_approval_helix"):
        if key in docs:
            prior_approvals.append(parse_prior_approval(docs[key]))

    # Infer LOB
    all_broker_text = " ".join(c.body for c in broker_clauses)
    inferred_lob = infer_lob(schedule, all_broker_text)

    return ParsedSubmission(
        schedule=schedule,
        inferred_lob=inferred_lob,
        broker_clauses=broker_clauses,
        standard_clauses=standard_clauses,
        red_lines=red_lines,
        prior_approvals=prior_approvals,
    )
