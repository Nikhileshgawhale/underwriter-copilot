"""
Prior approval retrieval and relevance ranking.

Ranking factors:
  1. Line of business match     — must match or be highly similar
  2. Clause topic overlap       — embedding cosine similarity (live) / keyword (demo)
  3. Scope comparison           — is the precedent broader/narrower than current ask?
  4. Transferability warning    — flag if underwriting note restricts reuse

In demo mode uses keyword matching + hard-coded analysis of Orion/Helix.
In live mode uses embedding similarity over the full prior approval text.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import List, Optional

from src.clause_comparator import ClauseDiff
from src.document_parser import PriorApproval, ParsedSubmission
from src import llm_client
from src.infra import search_index


@dataclass
class PrecedentMatch:
    finding_id: str
    prior_approval: PriorApproval
    similarity_score: float     # 0–1
    scope_verdict: str          # "NARROWER", "BROADER", "EQUIVALENT"
    lob_match: bool
    relevant: bool              # False if different LOB / non-transferable
    relevance_note: str         # explanation for underwriter
    caution: str                # any transferability warning


# ─────────────────────────────────────────────────────────────────────────────
# Cosine similarity (live mode)
# ─────────────────────────────────────────────────────────────────────────────

def _cosine(a: List[float], b: List[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    mag = math.sqrt(sum(x**2 for x in a)) * math.sqrt(sum(x**2 for x in b))
    return dot / mag if mag else 0.0


# ─────────────────────────────────────────────────────────────────────────────
# Demo-mode analysis — hand-crafted for the provided documents
# ─────────────────────────────────────────────────────────────────────────────

_DEMO_PRECEDENT_ANALYSIS = {
    # reference → (similarity, scope_verdict, relevant, relevance_note, caution)
    "ORION-UK-TPI-2024-118": (
        0.72,
        "NARROWER",
        True,
        (
            "Orion precedent covers newly acquired subsidiaries under UK TechPI — same "
            "line of business. However it is materially narrower: "
            "(a) only UK/EU incorporated entities; "
            "(b) ≤15% revenue threshold vs broker's 35%; "
            "(c) 60-day notification vs broker's 120-day; "
            "(d) explicitly excludes prior acts. "
            "Current submission asks for broader terms on each point."
        ),
        "Underwriting note states approval is binding for Orion risk only and must be "
        "assessed on its own merits for any other insured.",
    ),
    "HELIX-UK-DO-2023-041": (
        0.21,
        "EQUIVALENT",   # not meaningful since LOB differs
        False,
        (
            "Helix precedent is a Directors & Officers (D&O) policy — different line of "
            "business from the current Technology Professional Indemnity submission. "
            "The defence costs clause approved for Helix (individual insured persons in "
            "fraud proceedings) is not analogous to the broker's clause here. "
            "This precedent should NOT be cited."
        ),
        "Underwriting note explicitly states this is not transferable to a TechPI risk "
        "without separate underwriting review.",
    ),
}


def _demo_retrieve(diff: ClauseDiff, prior_approvals: List[PriorApproval], inferred_lob: str) -> List[PrecedentMatch]:
    matches: List[PrecedentMatch] = []
    for pa in prior_approvals:
        analysis = _DEMO_PRECEDENT_ANALYSIS.get(pa.reference)
        if analysis is None:
            continue
        sim, scope, relevant, note, caution = analysis
        lob_match = pa.lob.lower() == inferred_lob.lower()
        matches.append(PrecedentMatch(
            finding_id=diff.finding_id,
            prior_approval=pa,
            similarity_score=sim,
            scope_verdict=scope,
            lob_match=lob_match,
            relevant=relevant,
            relevance_note=note,
            caution=caution,
        ))
    # Sort: relevant first, then by similarity
    matches.sort(key=lambda m: (not m.relevant, -m.similarity_score))
    return matches


# ─────────────────────────────────────────────────────────────────────────────
# LLM-mode retrieval
# ─────────────────────────────────────────────────────────────────────────────

_PA_SYSTEM = """You are an insurance underwriting expert.
Given a current policy difference and a prior approval document, assess:
1. Is the prior approval from the same line of business?
2. How semantically similar is the prior approved clause to the current broker request?
3. Is the prior approval broader or narrower in scope?
4. Is the prior approval relevant as a precedent?
5. Any transferability cautions from the underwriting note?

Return JSON:
{
  "lob_match": bool,
  "similarity_score": float 0-1,
  "scope_verdict": "NARROWER"|"BROADER"|"EQUIVALENT",
  "relevant": bool,
  "relevance_note": "...",
  "caution": "..."
}"""


def _llm_retrieve(diff: ClauseDiff, pa: PriorApproval, inferred_lob: str) -> PrecedentMatch:
    import json
    user = (
        f"CURRENT SUBMISSION LOB: {inferred_lob}\n\n"
        f"POLICY DIFFERENCE:\n{diff.summary}\n"
        f"Broker evidence: {diff.evidence_broker}\n\n"
        f"PRIOR APPROVAL ({pa.reference} — {pa.insured}):\n{pa.body[:2000]}"
    )
    raw = llm_client.chat(_PA_SYSTEM, user, json_mode=True)
    if raw:
        try:
            d = json.loads(raw)
            return PrecedentMatch(
                finding_id=diff.finding_id,
                prior_approval=pa,
                similarity_score=float(d.get("similarity_score", 0.5)),
                scope_verdict=d.get("scope_verdict", "EQUIVALENT"),
                lob_match=bool(d.get("lob_match", False)),
                relevant=bool(d.get("relevant", False)),
                relevance_note=d.get("relevance_note", ""),
                caution=d.get("caution", ""),
            )
        except Exception:
            pass
    # Fallback
    return PrecedentMatch(
        finding_id=diff.finding_id, prior_approval=pa,
        similarity_score=0.0, scope_verdict="EQUIVALENT",
        lob_match=False, relevant=False,
        relevance_note="Analysis unavailable.", caution="",
    )


# ─────────────────────────────────────────────────────────────────────────────
# Public interface
# ─────────────────────────────────────────────────────────────────────────────

def index_priors(submission: ParsedSubmission) -> None:
    """Embed every prior approval and load it into Azure AI Search.
    No-op when Azure AI Search is not configured."""
    if not search_index.is_configured():
        return
    search_index.ensure_index()
    bodies = [pa.body for pa in submission.prior_approvals]
    vectors = llm_client.embed(bodies)
    docs = [
        {
            "ref": pa.reference, "text": pa.body, "lob": pa.lob,
            "scope": "", "vector": vec,
        }
        for pa, vec in zip(submission.prior_approvals, vectors)
    ]
    search_index.upload_precedents(docs)


def retrieve_precedents(
    diffs: List[ClauseDiff],
    submission: ParsedSubmission,
) -> dict[str, List[PrecedentMatch]]:
    """Return {finding_id: [PrecedentMatch, …]} for all diffs.

    Candidate priors are retrieved from Azure AI Search by hybrid
    (keyword + vector) search, then each candidate is assessed by the LLM for
    true relevance, scope, and transferability.
    """
    from openai import RateLimitError, APIError
    use_search = search_index.is_configured()
    by_ref = {pa.reference: pa for pa in submission.prior_approvals}
    result: dict[str, List[PrecedentMatch]] = {}
    for diff in diffs:
        try:
            if use_search:
                query_text = f"{diff.broker_clause.title} {diff.evidence_broker}"
                qvec = llm_client.embed([query_text])[0]
                hits = search_index.hybrid_search(query_text, qvec, k=len(by_ref))
                candidates = [by_ref[h["ref"]] for h in hits if h["ref"] in by_ref]
            else:
                # No Azure AI Search service available — assess every prior with
                # the real LLM directly (still no demo).
                candidates = list(submission.prior_approvals)

            matches = [
                _llm_retrieve(diff, pa, submission.inferred_lob) for pa in candidates
            ]
            matches.sort(key=lambda m: (not m.relevant, -m.similarity_score))
            result[diff.finding_id] = matches
        except (RateLimitError, APIError):
            result[diff.finding_id] = []
    return result
