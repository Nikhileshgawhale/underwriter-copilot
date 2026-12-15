"""
The review itself, independent of where it runs.

    parse (+ OCR) → clause comparison → evidence verification → red-line detection
    → precedent assessment → findings report

Used by the web app (src/api.py), the local CLI (src/main.py) and the
full-stack event-driven pipeline (src/pipeline.py), which wraps each stage with
Blob / Kafka / MongoDB / Azure SQL / Azure AI Search.
"""
from __future__ import annotations

import json
from typing import Callable, Optional

from src.document_parser import ParsedSubmission
from src.clause_comparator import compare_clauses
from src.red_line_detector import detect_violations
from src.precedent_retriever import retrieve_precedents, index_priors
from src.findings_generator import assemble_findings, export_json
from src import llm_client

# on_stage(stage_key, human_label, fraction_done 0–1)
StageCallback = Callable[[str, str, float], None]

STAGES = [
    ("compare", "Comparing clauses against the standard wording"),
    ("redlines", "Checking red lines"),
    ("precedents", "Assessing prior approvals"),
    ("assemble", "Assembling findings"),
]


def _noop(stage: str, label: str, frac: float) -> None:
    pass


def run_review(
    submission: ParsedSubmission,
    *,
    submission_ref: Optional[str] = None,
    on_stage: StageCallback = _noop,
    hooks: Optional[dict] = None,
) -> dict:
    """Run every analysis stage over an already-parsed submission and return the
    findings report (same shape as findings.json).

    hooks: optional {stage_key: fn(result)} called after each stage — the
    full-stack pipeline uses these to publish Kafka events and write audit rows.
    """
    hooks = hooks or {}
    ref = submission_ref or submission.schedule.get("Broker Reference") or "UPLOADED-SUBMISSION"

    on_stage("compare", STAGES[0][1], 0.10)
    diffs = compare_clauses(submission)
    hooks.get("compare", lambda _: None)(diffs)

    on_stage("redlines", STAGES[1][1], 0.45)
    violations = detect_violations(diffs, submission.red_lines)
    hooks.get("redlines", lambda _: None)(violations)

    on_stage("precedents", STAGES[2][1], 0.65)
    index_priors(submission)                 # no-op unless Azure AI Search is configured
    precedents = retrieve_precedents(diffs, submission)
    hooks.get("precedents", lambda _: None)(precedents)

    on_stage("assemble", STAGES[3][1], 0.95)
    findings = assemble_findings(diffs, violations, precedents, submission)
    report = json.loads(export_json(findings, submission, precedents))
    report["submission"]["broker_reference"] = report["submission"]["broker_reference"] or ref
    report["source_documents"] = submission.source_documents
    report["run"] = {
        "model": llm_client.model_name(),
        "clauses_reviewed": len(submission.broker_clauses),
        "findings": len(findings),
        "unverified_evidence": sum(1 for f in findings if not f.evidence_verified),
    }
    hooks.get("assemble", lambda _: None)(report)
    on_stage("done", "Review complete", 1.0)
    return report
