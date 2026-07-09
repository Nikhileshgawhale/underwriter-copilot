"""
Entry point for the AI-Assisted Policy Wording Review pipeline.

Usage:
    python -m src.main                      # demo mode (no API keys needed)
    python -m src.main --output report.json # also write JSON
    python -m src.main --output report.json --json-only

Environment variables for live mode:
    AZURE_OPENAI_ENDPOINT   your Azure OpenAI endpoint URL
    AZURE_OPENAI_API_KEY    your Azure OpenAI API key
    AZURE_CHAT_DEPLOYMENT   deployment name for GPT-4o (default: gpt-4o)
    AZURE_EMBED_DEPLOYMENT  deployment name for embeddings
    -- OR --
    OPENAI_API_KEY          standard OpenAI key
"""
import argparse
import sys
from pathlib import Path

# Add project root to path when running as script
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.config import DOCS, DEMO_MODE
from src.document_parser import parse_all
from src.clause_comparator import compare_clauses
from src.red_line_detector import detect_violations
from src.precedent_retriever import retrieve_precedents
from src.findings_generator import assemble_findings, render_console_report, export_json


def main():
    parser = argparse.ArgumentParser(description="AI Policy Wording Review")
    parser.add_argument("--output", "-o", help="Path to write JSON output", default=None)
    parser.add_argument("--json-only", action="store_true", help="Suppress console report")
    args = parser.parse_args()

    mode_label = "DEMO (no API calls)" if DEMO_MODE else "LIVE (Azure OpenAI)"
    print(f"\n  Mode: {mode_label}\n")

    print("  [1/5] Parsing documents …")
    submission = parse_all(DOCS)
    print(f"        Broker clauses:   {len(submission.broker_clauses)}")
    print(f"        Standard clauses: {len(submission.standard_clauses)}")
    print(f"        Red lines:        {len(submission.red_lines)}")
    print(f"        Prior approvals:  {len(submission.prior_approvals)}")
    print(f"        Inferred LOB:     {submission.inferred_lob}")

    print("\n  [2/5] Comparing clauses against standard wording …")
    diffs = compare_clauses(submission)
    print(f"        Differences found: {len(diffs)}")

    print("\n  [3/5] Detecting red-line violations …")
    violations = detect_violations(diffs, submission.red_lines)
    print(f"        Violations found: {len(violations)}")

    print("\n  [4/5] Retrieving and ranking prior approvals …")
    precedents = retrieve_precedents(diffs, submission)
    print(f"        Precedent matches evaluated: {sum(len(v) for v in precedents.values())}")

    print("\n  [5/5] Assembling findings …")
    findings = assemble_findings(diffs, violations, precedents, submission)
    print(f"        Total findings: {len(findings)}")

    if not args.json_only:
        print()
        print(render_console_report(findings, submission))

    if args.output:
        out_path = Path(args.output)
        out_path.write_text(export_json(findings, submission), encoding="utf-8")
        print(f"\n  JSON report written to: {out_path.resolve()}")


if __name__ == "__main__":
    main()
