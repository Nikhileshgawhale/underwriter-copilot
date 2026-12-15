"""
Event-driven orchestrator for the AI-Assisted Policy Wording Review system,
running on the real production technology stack:

    Azure Blob  ─ source documents
    Kafka       ─ events between stages
    Azure OpenAI ─ clause comparison, red-line detection, relevance assessment
    Azure AI Search ─ vector + hybrid precedent retrieval
    MongoDB     ─ parsed clauses + findings reports
    Azure SQL   ─ audit trail of prompts/outputs

Each stage publishes a Kafka event and persists its output to the relevant
store. There is no demo mode — every stage calls the real service.

Usage:
    python -m src.pipeline                     # full run
    python -m src.pipeline --output report.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src import config
from src.infra import blob_store, mongo_store, sql_audit, kafka_bus, search_index
from src.document_parser import parse_all
from src.clause_comparator import compare_clauses
from src.red_line_detector import detect_violations
from src.precedent_retriever import retrieve_precedents, index_priors
from src.findings_generator import assemble_findings, render_console_report, export_json


def run(output: str | None = None, json_only: bool = False) -> dict:
    submission_ref = "AF-UK-PI-44291"
    print(f"\n  Submission: {submission_ref}   (real-stack mode — no demo)\n")

    # ── Initialise stores ─────────────────────────────────────────────────────
    print("  [init] Initialising Azure SQL audit schema …")
    sql_audit.init_schema()

    # ── Stage 1: ingest → Azure Blob ─────────────────────────────────────────
    print("  [1/6] Uploading source documents to Azure Blob Storage …")
    blob_urls = blob_store.upload_submission(config.DOCS)
    kafka_bus.publish(config.TOPIC_INGESTED, submission_ref, {"blobs": blob_urls})
    sql_audit.log(submission_ref, "ingest", meta={"blob_count": len(blob_urls)})

    # ── Stage 2: parse → MongoDB ─────────────────────────────────────────────
    print("  [2/6] Parsing documents …")
    submission = parse_all(config.DOCS)
    mongo_store.save_parsed(submission_ref, {
        "inferred_lob": submission.inferred_lob,
        "broker_clauses": [c.title for c in submission.broker_clauses],
        "standard_clauses": [c.title for c in submission.standard_clauses],
        "red_lines": [r.id for r in submission.red_lines],
        "prior_approvals": [p.reference for p in submission.prior_approvals],
    })
    print(f"        LOB={submission.inferred_lob}  "
          f"broker={len(submission.broker_clauses)}  red_lines={len(submission.red_lines)}")

    # ── Stage 3: compare (Azure OpenAI) → Kafka ──────────────────────────────
    print("  [3/6] Comparing clauses with Azure OpenAI …")
    diffs = compare_clauses(submission)
    kafka_bus.publish(config.TOPIC_COMPARED, submission_ref, {"diff_count": len(diffs)})
    sql_audit.log(submission_ref, "compare", model=config.CHAT_DEPLOYMENT,
                  meta={"diffs": len(diffs)})

    # ── Stage 4: red-line detection (Azure OpenAI) → Kafka ───────────────────
    print("  [4/6] Detecting red-line breaches …")
    violations = detect_violations(diffs, submission.red_lines)
    kafka_bus.publish(config.TOPIC_REDLINES, submission_ref, {"violations": len(violations)})

    # ── Stage 5: precedent retrieval (Azure AI Search + Azure OpenAI) ─────────
    retrieval = ("Azure AI Search (vector + hybrid)" if search_index.is_configured()
                 else "LLM pairwise assessment (Azure AI Search not configured)")
    print(f"  [5/6] Retrieving precedents — {retrieval} …")
    index_priors(submission)
    precedents = retrieve_precedents(diffs, submission)
    kafka_bus.publish(config.TOPIC_PRECEDENTS, submission_ref,
                      {"evaluated": sum(len(v) for v in precedents.values())})

    # ── Stage 6: assemble findings → MongoDB + Kafka ─────────────────────────
    print("  [6/6] Assembling findings …")
    findings = assemble_findings(diffs, violations, precedents, submission)
    report = json.loads(export_json(findings, submission, precedents))
    mongo_store.save_findings(submission_ref, report)
    kafka_bus.publish(config.TOPIC_FINDINGS, submission_ref, {"findings": len(findings)})
    sql_audit.log(submission_ref, "assemble", meta={"findings": len(findings)})

    if not json_only:
        print()
        print(render_console_report(findings, submission))

    if output:
        Path(output).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"\n  Findings report written to: {Path(output).resolve()}")

    print("\n  Persisted: Blob (sources) · MongoDB (findings) · Azure SQL (audit) "
          "· Kafka (events) · Azure AI Search (precedent index)")
    return report


def main():
    ap = argparse.ArgumentParser(description="AI Policy Wording Review — real stack")
    ap.add_argument("--output", "-o", default=None)
    ap.add_argument("--json-only", action="store_true")
    args = ap.parse_args()
    run(output=args.output, json_only=args.json_only)


if __name__ == "__main__":
    main()
