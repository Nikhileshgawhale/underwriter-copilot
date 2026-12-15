"""
Clause-level comparison: broker wording vs insurer standard.

Strategy
────────
1. Semantic pairing  — for each broker clause, find the closest standard clause
   using keyword/title matching (demo) or embedding cosine similarity (live).
2. Diff analysis     — LLM prompt to identify material differences; in demo
   mode this uses deterministic keyword rules tuned to the provided documents.
3. Returns a list of ClauseDiff objects for downstream red-line detection.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from src.document_parser import Clause, ParsedSubmission
from src import llm_client


@dataclass
class ClauseDiff:
    finding_id: str
    broker_clause: Clause
    standard_clause: Optional[Clause]       # None if no matching standard clause
    issue_type: str                          # "BROADENED", "ADDED", "REMOVED", "NO_MATCH"
    summary: str                             # one-sentence description
    evidence_broker: str                     # exact quote from broker
    evidence_standard: str                   # exact quote from standard (or "N/A")
    severity: str                            # "RED_LINE", "MATERIAL", "MINOR"
    confidence: float                        # 0–1
    evidence_verified: bool = True           # both quotes found verbatim in their source clause


# A finding whose quotes cannot be found in the source text may rest on a
# paraphrase or a hallucination: never let it look more certain than this.
UNVERIFIED_CONFIDENCE_CAP = 0.5


def _canon(text: str) -> str:
    """Lower-case, unify quotes/dashes, collapse whitespace, drop trailing ellipses."""
    text = (text or "").lower()
    for a, b in (("\u2018", "'"), ("\u2019", "'"), ("\u201c", '"'), ("\u201d", '"'),
                 ("\u2013", "-"), ("\u2014", "-")):
        text = text.replace(a, b)
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"(\s*(\.\.\.|\u2026))+$", "", text).strip(" \"'")


def quote_in_source(quote: str, source: str) -> bool:
    """True when the quote appears verbatim (modulo whitespace/case/quote style)
    in the source text. A quote cut with '...' is checked part by part."""
    q, src = _canon(quote), _canon(source)
    if not q:
        return False
    parts = [p.strip(" \"'") for p in re.split(r"\.\.\.|\u2026", q) if p.strip(" \"'")]
    return all(p in src for p in parts)


def verify_evidence(diff: "ClauseDiff") -> "ClauseDiff":
    """Check both quotes against their source clauses; cap confidence if either fails."""
    broker_ok = quote_in_source(diff.evidence_broker, diff.broker_clause.body)
    std = diff.evidence_standard or ""
    if diff.standard_clause is None or std.upper().startswith("N/A"):
        std_ok = True
    else:
        std_ok = quote_in_source(std, diff.standard_clause.body)
    diff.evidence_verified = broker_ok and std_ok
    if not diff.evidence_verified:
        diff.confidence = min(diff.confidence, UNVERIFIED_CONFIDENCE_CAP)
    return diff


# ─────────────────────────────────────────────────────────────────────────────
# Semantic pairing
# ─────────────────────────────────────────────────────────────────────────────

# Keyword-based title mapping used in demo mode
_TITLE_MAP = {
    "insuring clause":          "insuring clause",
    "defence costs":            "defence costs",
    "defense costs":            "defence costs",
    "contractual liability":    "contractual liability",
    "acquisitions":             "acquisitions and new subsidiaries",
    "acquired":                 "acquisitions and new subsidiaries",
    "prior acts":               "acquisitions and new subsidiaries",
    "network security":         "network security, privacy and media",
    "cyber":                    "network security, privacy and media",
    "privacy":                  "network security, privacy and media",
    "media":                    "network security, privacy and media",
    "territory":                "territorial scope",
    "jurisdiction":             "territorial scope",
    "notification":             "notification",
    "definitions":              "definitions",
}

def _normalise_title(t: str) -> str:
    return t.lower().strip()


def _find_standard_match(broker: Clause, standard_clauses: List[Clause]) -> Optional[Clause]:
    """Keyword heuristic to pair broker clause with most relevant standard clause."""
    b_title = _normalise_title(broker.title)
    b_body  = (broker.body or "").lower()

    # Direct title keyword match
    for keyword, target in _TITLE_MAP.items():
        if keyword in b_title or keyword in b_body[:200]:
            for sc in standard_clauses:
                if target in _normalise_title(sc.title):
                    return sc

    # Fallback: substring overlap on title words
    b_words = set(re.findall(r"\w{4,}", b_title))
    best, best_score = None, 0
    for sc in standard_clauses:
        s_words = set(re.findall(r"\w{4,}", _normalise_title(sc.title)))
        overlap = len(b_words & s_words)
        if overlap > best_score:
            best_score = overlap
            best = sc
    return best if best_score > 0 else None


# ─────────────────────────────────────────────────────────────────────────────
# Demo-mode deterministic analysis
# Rules tuned to the reference standard wording and red-line set.
# ─────────────────────────────────────────────────────────────────────────────

_DEMO_RULES: List[Tuple[str, str, str, str, str, float]] = [
    # (keyword_in_broker_body, issue_type, summary, evidence_snippet, severity, confidence)
    (
        "in addition to the limit of indemnity",
        "BROADENED",
        "Defence Costs payable in addition to (not within) the Limit of Indemnity — breaches RL-03.",
        "Defence Costs shall be payable by the Insurer in addition to the Limit of Indemnity and shall be advanced on an ongoing basis.",
        "RED_LINE",
        0.98,
    ),
    (
        "associated company",
        "BROADENED",
        "Insured definition includes 'associated company' — catch-all language prohibited by RL-01.",
        "any past, present or future subsidiary, associated company, joint venture, or other entity over which the Named Insured exercises management control",
        "RED_LINE",
        0.96,
    ),
    (
        "claims brought anywhere in the world",
        "BROADENED",
        "Worldwide jurisdiction including USA/Canada without endorsement — breaches RL-05.",
        "This Policy applies to Claims brought anywhere in the world and in any court, tribunal or forum of competent jurisdiction.",
        "RED_LINE",
        0.97,
    ),
    (
        "liability assumed by the insured under any written contract",
        "BROADENED",
        "Contractual liability cover extends to any written contract in ordinary course of business — breaches RL-06.",
        "The Insurer shall cover liability assumed by the Insured under any written contract, provided such contract was entered into in the ordinary course of the Insured's business.",
        "RED_LINE",
        0.95,
    ),
    (
        "acts occurring before the date of acquisition",
        "BROADENED",
        "Automatic prior-acts cover for acquired entities without separate endorsement — breaches RL-02.",
        "this Policy shall respond to Claims arising from acts occurring before the date of acquisition, creation or formation",
        "RED_LINE",
        0.97,
    ),
    (
        "ninety (90) days after expiry",
        "BROADENED",
        "Notification window extended to 90 days post-expiry vs standard 30 days — material departure.",
        "no later than ninety (90) days after expiry of the Period of Insurance",
        "MATERIAL",
        0.90,
    ),
    (
        "automatically includes cover for any claim arising out of",
        "ADDED",
        "Blanket automatic cyber/privacy/media cover in base wording without separate module — breaches RL-04.",
        "This Policy automatically includes cover for any Claim arising out of: (a) unauthorised access to systems; (b) privacy breach ...",
        "RED_LINE",
        0.96,
    ),
]


def _demo_analyse(broker: Clause, standard: Optional[Clause], finding_id: str) -> Optional[ClauseDiff]:
    b_body_lower = broker.body.lower()

    for kw, issue_type, summary, evidence_broker, severity, confidence in _DEMO_RULES:
        if kw.lower() in b_body_lower:
            evidence_standard = standard.body[:300] if standard else "N/A — no equivalent standard clause."
            return ClauseDiff(
                finding_id=finding_id,
                broker_clause=broker,
                standard_clause=standard,
                issue_type=issue_type,
                summary=summary,
                evidence_broker=evidence_broker,
                evidence_standard=evidence_standard,
                severity=severity,
                confidence=confidence,
            )
    return None


# ─────────────────────────────────────────────────────────────────────────────
# LLM-mode analysis (live)
# ─────────────────────────────────────────────────────────────────────────────

_COMPARE_SYSTEM = """You are an expert insurance policy analyst.
You will be given a broker clause and the insurer's equivalent standard clause.
Identify material differences in coverage scope, obligation, or risk.
Return JSON with keys:
  issue_type: "BROADENED" | "REMOVED" | "ADDED" | "EQUIVALENT"
  summary: one-sentence description of the key difference
  evidence_broker: exact quote (≤ 200 chars) from the broker clause that differs
  evidence_standard: exact quote (≤ 200 chars) from standard clause for comparison
  severity: "RED_LINE" | "MATERIAL" | "MINOR"
  confidence: float 0-1
If clauses are equivalent, set issue_type to "EQUIVALENT"."""


def _llm_analyse(broker: Clause, standard: Optional[Clause], finding_id: str) -> Optional[ClauseDiff]:
    import json

    std_text = standard.body if standard else "No equivalent standard clause found."
    user_prompt = (
        f"BROKER CLAUSE ({broker.clause_id} — {broker.title}):\n{broker.body}\n\n"
        f"STANDARD CLAUSE:\n{std_text}"
    )
    raw = llm_client.chat(
        system=_COMPARE_SYSTEM,
        user=user_prompt,
        json_mode=True,
    )
    if not raw:
        return None

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None

    if data.get("issue_type") == "EQUIVALENT":
        return None

    return ClauseDiff(
        finding_id=finding_id,
        broker_clause=broker,
        standard_clause=standard,
        issue_type=data.get("issue_type", "BROADENED"),
        summary=data.get("summary", ""),
        evidence_broker=data.get("evidence_broker", ""),
        evidence_standard=data.get("evidence_standard", "N/A"),
        severity=data.get("severity", "MATERIAL"),
        confidence=float(data.get("confidence", 0.8)),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Public interface
# ─────────────────────────────────────────────────────────────────────────────

def compare_clauses(submission: ParsedSubmission) -> List[ClauseDiff]:
    diffs: List[ClauseDiff] = []
    finding_counter = 1

    from openai import RateLimitError, APIError
    for broker_clause in submission.broker_clauses:
        standard_match = _find_standard_match(broker_clause, submission.standard_clauses)

        fid = f"F-{finding_counter:03d}"

        try:
            diff = _llm_analyse(broker_clause, standard_match, fid)
        except (RateLimitError, APIError) as e:
            # Free-tier rate limit exhausted for this clause — skip and continue
            # so the run completes with the clauses that did process.
            print(f"        [skip] {broker_clause.title}: {type(e).__name__}")
            continue

        if diff:
            diffs.append(verify_evidence(diff))
            finding_counter += 1

    # Deduplicate findings with identical evidence_broker
    seen: set = set()
    unique: List[ClauseDiff] = []
    for d in diffs:
        key = d.evidence_broker[:80].lower()
        if key not in seen:
            seen.add(key)
            unique.append(d)

    # Re-number sequentially
    for i, d in enumerate(unique, 1):
        d.finding_id = f"F-{i:03d}"

    return unique
