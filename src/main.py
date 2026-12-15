"""
Run a review locally from the command line — no Kafka / MongoDB / SQL / Azure
needed, only an LLM key (OPENAI_API_KEY, OPENAI_BASE_URL for a local model, or
Azure OpenAI) in .env.

Usage:
    python -m src.main                                   # the synthetic sample in samples/
    python -m src.main -o report.json                    # also write the JSON report
    python -m src.main --broker wording.pdf endt1.pdf \\
                       --standard standard.docx --red-lines red_lines.xlsx \\
                       --priors prior1.pdf --schedule schedule.pdf -o report.json

Any wording may be DOCX, PDF (text or scanned), an image or TXT; scanned pages
are OCR'd with Tesseract.

For the full event-driven stack (Blob, Kafka, MongoDB, Azure SQL, Azure AI
Search) use `python -m src.pipeline`.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src import config
from src.document_parser import parse_all, parse_documents
from src.review import run_review
from src.findings_generator import render_report_dict


def main() -> None:
    ap = argparse.ArgumentParser(description="AI policy wording review (local)")
    ap.add_argument("--broker", nargs="+", type=Path, help="broker base wording, then endorsements")
    ap.add_argument("--standard", nargs="+", type=Path, help="insurer standard wording(s)")
    ap.add_argument("--red-lines", type=Path, help=".xlsx / .csv / document of red lines")
    ap.add_argument("--priors", nargs="*", type=Path, default=[], help="prior approval records")
    ap.add_argument("--schedule", type=Path, help="submission schedule (optional)")
    ap.add_argument("--output", "-o", type=Path, help="write the JSON report here")
    ap.add_argument("--json-only", action="store_true", help="suppress the console report")
    args = ap.parse_args()

    custom = args.broker or args.standard or args.red_lines
    if custom and not (args.broker and args.standard and args.red_lines):
        ap.error("--broker, --standard and --red-lines are all required for your own documents")

    print("\n  Parsing documents (OCR where needed) …")
    if custom:
        submission = parse_documents(broker=args.broker, standard=args.standard,
                                     red_lines=args.red_lines, priors=args.priors,
                                     schedule=args.schedule)
    else:
        submission = parse_all(config.DOCS)
    for d in submission.source_documents:
        extra = f", OCR confidence {d['ocr_confidence']:.0%}" if d.get("ocr_confidence") else ""
        print(f"        {d['role']:<15} {d['name']}  [{d['method']}{extra}]")

    report = run_review(
        submission,
        on_stage=lambda key, label, frac: key != "done" and print(f"  {label} …"),
    )

    if not args.json_only:
        print()
        print(render_report_dict(report))
    if args.output:
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"\n  JSON report written to: {args.output.resolve()}")


if __name__ == "__main__":
    main()
