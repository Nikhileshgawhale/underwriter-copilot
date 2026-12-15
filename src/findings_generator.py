"""
Assembles ClauseDiff + RedLineViolation + PrecedentMatch into structured findings
and renders them as a human-readable report.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from src.clause_comparator import ClauseDiff
from src.red_line_detector import RedLineViolation
from src.precedent_retriever import PrecedentMatch
from src.document_parser import ParsedSubmission


@dataclass
class Finding:
    finding_id: str
    submission_clause: str          # clause ID + title
    issue_type: str
    severity: str                   # "RED_LINE" | "MATERIAL" | "MINOR"
    why_it_matters: str
    evidence_broker: str
    evidence_standard: str
    comparison_source: str
    red_line_ids: List[str]
    prior_approval_refs: List[str]  # relevant precedents
    prior_approval_verdict: str     # plain-English summary
    recommended_action: str
    confidence: float
    evidence_verified: bool = True


def _recommended_action(severity: str, red_lines: List[str], precedents: List[PrecedentMatch]) -> str:
    if severity == "RED_LINE":
        return (
            "DECLINE / REFER TO UNDERWRITING COMMITTEE — this clause breaches an absolute "
            "red line. Broker must remove or amend before cover can be offered."
        )
    relevant = [p for p in precedents if p.relevant]
    if relevant:
        narrower = [p for p in relevant if p.scope_verdict == "NARROWER"]
        if narrower:
            return (
                "NEGOTIATE — a narrower version has been approved previously "
                f"({', '.join(p.prior_approval.reference for p in narrower)}). "
                "Current ask is broader; discuss reduced terms with broker."
            )
        return (
            "REFER TO UNDERWRITING — prior approval exists but assess on own merits "
            f"({', '.join(p.prior_approval.reference for p in relevant)})."
        )
    if severity == "MATERIAL":
        return "REFER TO UNDERWRITING — material departure from standard; no prior precedent. Obtain senior sign-off."
    return "MONITOR — minor departure; document and note in file."


def _prior_approval_verdict(precedents: List[PrecedentMatch]) -> str:
    if not precedents:
        return "No prior approvals on file."
    parts = []
    for pm in precedents:
        if pm.relevant:
            parts.append(
                f"{pm.prior_approval.reference} ({pm.prior_approval.lob}): "
                f"similarity {pm.similarity_score:.0%}, scope {pm.scope_verdict}. "
                f"{pm.relevance_note[:200]}"
            )
        else:
            parts.append(
                f"{pm.prior_approval.reference} ({pm.prior_approval.lob}): "
                f"NOT RELEVANT — {pm.relevance_note[:120]}"
            )
    return " | ".join(parts)


def assemble_findings(
    diffs: List[ClauseDiff],
    violations: List[RedLineViolation],
    precedents: Dict[str, List[PrecedentMatch]],
    submission: ParsedSubmission,
) -> List[Finding]:

    # Index violations by finding_id
    rl_index: Dict[str, List[RedLineViolation]] = {}
    for v in violations:
        rl_index.setdefault(v.finding_id, []).append(v)

    findings: List[Finding] = []
    for diff in diffs:
        fid = diff.finding_id
        rl_violations = rl_index.get(fid, [])
        prec_matches = precedents.get(fid, [])

        severity = diff.severity
        if rl_violations:
            severity = "RED_LINE"

        finding = Finding(
            finding_id=fid,
            submission_clause=f"{diff.broker_clause.clause_id} — {diff.broker_clause.title}",
            issue_type=diff.issue_type,
            severity=severity,
            why_it_matters=diff.summary,
            evidence_broker=diff.evidence_broker,
            evidence_standard=diff.evidence_standard,
            comparison_source=diff.standard_clause.source if diff.standard_clause else "No standard equivalent",
            red_line_ids=[v.red_line.id for v in rl_violations],
            prior_approval_refs=[
                pm.prior_approval.reference for pm in prec_matches if pm.relevant
            ],
            prior_approval_verdict=_prior_approval_verdict(prec_matches),
            recommended_action=_recommended_action(severity, [v.red_line.id for v in rl_violations], prec_matches),
            confidence=diff.confidence,
            evidence_verified=diff.evidence_verified,
        )
        findings.append(finding)

    # Sort: red lines first, then material, then minor
    _order = {"RED_LINE": 0, "MATERIAL": 1, "MINOR": 2}
    findings.sort(key=lambda f: _order.get(f.severity, 9))
    return findings


# ─────────────────────────────────────────────────────────────────────────────
# Console report renderer
# ─────────────────────────────────────────────────────────────────────────────

def render_console_report(findings: List[Finding], submission: ParsedSubmission) -> str:
    sep = "─" * 100
    lines = [
        sep,
        "  AI-ASSISTED POLICY WORDING REVIEW — FINDINGS REPORT",
        sep,
        f"  Insured:          {submission.schedule.get('Insured', 'N/A')}",
        f"  Broker Reference: {submission.schedule.get('Broker Reference', 'N/A')}",
        f"  Inferred LOB:     {submission.inferred_lob}",
        f"  Period:           {submission.schedule.get('Period of Insurance', 'N/A')}",
        f"  Total findings:   {len(findings)} "
        f"({sum(1 for f in findings if f.severity=='RED_LINE')} red-line, "
        f"{sum(1 for f in findings if f.severity=='MATERIAL')} material, "
        f"{sum(1 for f in findings if f.severity=='MINOR')} minor)",
        sep,
        "",
    ]

    for f in findings:
        sev_label = {"RED_LINE": "🔴 RED LINE", "MATERIAL": "🟠 MATERIAL", "MINOR": "🟡 MINOR"}.get(f.severity, f.severity)
        lines += [
            f"  [{f.finding_id}] {sev_label}  |  Confidence: {f.confidence:.0%}",
            f"  Clause:      {f.submission_clause}",
            f"  Issue type:  {f.issue_type}",
            f"  Why it matters: {f.why_it_matters}",
            f"  Evidence (broker):   \"{f.evidence_broker[:180]}\"",
            f"  Evidence (standard): \"{f.evidence_standard[:180]}\"",
            f"  Comparison source:   {f.comparison_source}",
        ]
        if f.red_line_ids:
            lines.append(f"  Triggers red lines:  {', '.join(f.red_line_ids)}")
        lines.append(f"  Prior approvals:     {f.prior_approval_verdict[:200]}")
        lines.append(f"  Recommended action:  {f.recommended_action}")
        lines.append("")

    lines.append(sep)
    lines.append(
        "  NOTE: This is an AI-assisted analysis. All findings require underwriter review.\n"
        "  The underwriter has final authority. Evidence citations must be verified against\n"
        "  source documents before any coverage decision is made."
    )
    lines.append(sep)
    return "\n".join(lines)


def _precedent_records(precedents: Optional[Dict[str, List[PrecedentMatch]]]) -> List[dict]:
    """One record per prior approval, keeping the strongest match across findings."""
    best: Dict[str, PrecedentMatch] = {}
    for matches in (precedents or {}).values():
        for pm in matches:
            ref = pm.prior_approval.reference
            if ref not in best or pm.similarity_score > best[ref].similarity_score:
                best[ref] = pm
    records = [
        {
            "ref": ref,
            "lob": pm.prior_approval.lob,
            "relevant": pm.relevant,
            "similarity": round(pm.similarity_score, 2),
            "scope": pm.scope_verdict if pm.relevant else "N/A",
            "note": pm.relevance_note,
            "caution": pm.caution,
        }
        for ref, pm in best.items()
    ]
    # Relevant precedents first, then by similarity
    records.sort(key=lambda r: (not r["relevant"], -r["similarity"]))
    return records


def render_report_dict(report: dict) -> str:
    """Console rendering of an exported report (dict form, as in findings.json)."""
    sub, findings = report["submission"], report["findings"]
    sep = "─" * 100
    lines = [sep, "  AI-ASSISTED POLICY WORDING REVIEW — FINDINGS REPORT", sep,
             f"  Insured:          {sub.get('insured') or 'N/A'}",
             f"  Broker Reference: {sub.get('broker_reference') or 'N/A'}",
             f"  Inferred LOB:     {sub.get('inferred_lob')}",
             f"  Total findings:   {len(findings)}", sep, ""]
    for f in findings:
        flag = "" if f.get("evidence_verified", True) else "  ⚠ evidence not found verbatim"
        lines += [
            f"  [{f['finding_id']}] {f['severity']}  |  Confidence: {f['confidence']:.0%}{flag}",
            f"  Clause:      {f['submission_clause']}",
            f"  Why:         {f['why_it_matters']}",
            f"  Broker:      \"{f['evidence_broker'][:180]}\"",
            f"  Standard:    \"{f['evidence_standard'][:180]}\"",
        ]
        if f["red_line_ids"]:
            lines.append(f"  Red lines:   {', '.join(f['red_line_ids'])}")
        lines += [f"  Action:      {f['recommended_action']}", ""]
    lines += [sep, "  AI-assisted analysis — every finding requires underwriter review.", sep]
    return "\n".join(lines)


def export_json(
    findings: List[Finding],
    submission: ParsedSubmission,
    precedents: Optional[Dict[str, List[PrecedentMatch]]] = None,
) -> str:
    output = {
        "submission": {
            "insured": submission.schedule.get("Insured", ""),
            "broker_reference": submission.schedule.get("Broker Reference", ""),
            "inferred_lob": submission.inferred_lob,
            "period": submission.schedule.get("Period of Insurance", ""),
        },
        "findings": [
            {
                "finding_id": f.finding_id,
                "submission_clause": f.submission_clause,
                "issue_type": f.issue_type,
                "severity": f.severity,
                "why_it_matters": f.why_it_matters,
                "evidence_broker": f.evidence_broker,
                "evidence_standard": f.evidence_standard,
                "comparison_source": f.comparison_source,
                "red_line_ids": f.red_line_ids,
                "prior_approval_refs": f.prior_approval_refs,
                "prior_approval_verdict": f.prior_approval_verdict,
                "recommended_action": f.recommended_action,
                "confidence": f.confidence,
                "evidence_verified": f.evidence_verified,
            }
            for f in findings
        ],
        "precedents": _precedent_records(precedents),
    }
    return json.dumps(output, indent=2)
