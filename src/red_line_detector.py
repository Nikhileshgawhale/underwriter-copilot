"""
Red-line detection.

Maps each ClauseDiff to any violated red lines by:
  1. Category keyword matching (demo mode)
  2. LLM semantic evaluation (live mode)

Red lines are narrative statements — not structured rules — so they require
interpretation, not simple pattern matching.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import List, Optional

from src.clause_comparator import ClauseDiff
from src.document_parser import RedLine
from src import llm_client


@dataclass
class RedLineViolation:
    finding_id: str
    red_line: RedLine
    clause_diff: ClauseDiff
    explanation: str        # why this diff triggers this red line
    confidence: float


# ─────────────────────────────────────────────────────────────────────────────
# Demo-mode keyword mapping
# ─────────────────────────────────────────────────────────────────────────────

# Maps keywords that appear in ClauseDiff.evidence_broker to red-line IDs
_KEYWORD_TO_RL: List[tuple[str, str]] = [
    ("associated company",               "RL-01"),
    ("joint venture",                    "RL-01"),
    ("management control",               "RL-01"),
    ("acts occurring before",            "RL-02"),
    ("prior to the date of acquisition", "RL-02"),
    ("in addition to the limit",         "RL-03"),
    ("advanced on an ongoing basis",     "RL-03"),
    ("automatically includes cover",     "RL-04"),
    ("cyber",                            "RL-04"),
    ("media liability",                  "RL-04"),
    ("privacy breach",                   "RL-04"),
    ("anywhere in the world",            "RL-05"),
    ("usa and canada",                   "RL-05"),
    ("usa or canada",                    "RL-05"),
    ("any written contract",             "RL-06"),
    ("ordinary course of",               "RL-06"),
]


def _demo_detect(diff: ClauseDiff, red_lines: List[RedLine]) -> List[RedLineViolation]:
    violations: List[RedLineViolation] = []
    evidence_lower = (diff.evidence_broker + " " + diff.broker_clause.body).lower()
    rl_map = {rl.id: rl for rl in red_lines}
    triggered: set[str] = set()

    for keyword, rl_id in _KEYWORD_TO_RL:
        if keyword.lower() in evidence_lower and rl_id not in triggered:
            rl = rl_map.get(rl_id)
            if rl:
                triggered.add(rl_id)
                violations.append(RedLineViolation(
                    finding_id=diff.finding_id,
                    red_line=rl,
                    clause_diff=diff,
                    explanation=(
                        f"The broker clause contains '{keyword}', which directly conflicts "
                        f"with red line {rl_id} ({rl.category}): {rl.statement[:120]}…"
                    ),
                    confidence=0.95,
                ))
    return violations


# ─────────────────────────────────────────────────────────────────────────────
# LLM-mode detection
# ─────────────────────────────────────────────────────────────────────────────

_RL_SYSTEM = """You are a senior insurance underwriting compliance analyst.
You are given a policy wording difference and a set of red-line rules.
For each red line, determine whether the difference violates it.
Return JSON: {"violations": [{"rl_id": "...", "explanation": "...", "confidence": 0-1}]}
Only include genuine violations. If none, return {"violations": []}."""


def _llm_detect(diff: ClauseDiff, red_lines: List[RedLine]) -> List[RedLineViolation]:
    rl_block = "\n".join(
        f"{rl.id} [{rl.category}]: {rl.statement}" for rl in red_lines
    )
    user = (
        f"POLICY DIFFERENCE:\n"
        f"Broker clause ({diff.broker_clause.clause_id} — {diff.broker_clause.title}):\n"
        f"{diff.evidence_broker}\n\n"
        f"Standard position:\n{diff.evidence_standard}\n\n"
        f"RED LINES:\n{rl_block}"
    )
    raw = llm_client.chat(_RL_SYSTEM, user, json_mode=True)
    if not raw:
        return []

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []

    rl_map = {rl.id: rl for rl in red_lines}
    violations: List[RedLineViolation] = []
    for v in data.get("violations", []):
        rl = rl_map.get(v.get("rl_id", ""))
        if rl:
            violations.append(RedLineViolation(
                finding_id=diff.finding_id,
                red_line=rl,
                clause_diff=diff,
                explanation=v.get("explanation", ""),
                confidence=float(v.get("confidence", 0.8)),
            ))
    return violations


# ─────────────────────────────────────────────────────────────────────────────
# Public interface
# ─────────────────────────────────────────────────────────────────────────────

def detect_violations(
    diffs: List[ClauseDiff],
    red_lines: List[RedLine],
) -> List[RedLineViolation]:
    from openai import RateLimitError, APIError
    all_violations: List[RedLineViolation] = []
    for diff in diffs:
        try:
            all_violations.extend(_llm_detect(diff, red_lines))
        except (RateLimitError, APIError):
            continue
    return all_violations
