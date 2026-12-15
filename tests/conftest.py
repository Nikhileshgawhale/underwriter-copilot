"""Shared fixtures. The LLM is replaced by a deterministic fake so the whole
review — parsing, OCR, comparison, evidence checks, red lines, precedents,
report and API — is tested without a key or network."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
SAMPLES = ROOT / "samples"

from src import ocr  # noqa: E402

requires_tesseract = pytest.mark.skipif(not ocr.tesseract_available(), reason="Tesseract not installed")

# Keywords the fake model "notices" in a broker clause → red line it reports.
_FAKE_RED_LINES = {
    "associated company": "RL-01", "acts occurring before": "RL-02",
    "in addition to the limit": "RL-03", "automatically includes cover": "RL-04",
    "anywhere in the world": "RL-05", "any written contract": "RL-06",
}


def fake_chat(system: str, user: str, json_mode: bool = False, temperature: float = 0.1,
              hallucinate: bool = False) -> str:
    if "policy analyst" in system:                       # clause comparison
        m = re.search(r"BROKER CLAUSE \((.+?)\):\n(.*?)\n\nSTANDARD CLAUSE:\n(.*)", user, re.S)
        title, broker, standard = m.group(1), m.group(2), m.group(3)
        if any(t in title for t in ("INSURING", "EXCESS")):
            return json.dumps({"issue_type": "EQUIVALENT"})
        # Quote the sentence that carries the difference (or the first one).
        sentences = re.split(r"(?<=[.;])\s+", broker)
        hit = next((x for x in sentences if any(k in x.lower() for k in _FAKE_RED_LINES)), sentences[0])
        quote = "Cover applies worldwide without limit." if hallucinate else hit[:200]
        return json.dumps({
            "issue_type": "BROADENED", "summary": f"{title} is broader than standard.",
            "evidence_broker": quote, "evidence_standard": standard[:100],
            "severity": "MATERIAL", "confidence": 0.9,
        })
    if "RED LINES:" in user:                              # red-line detection
        low = user.lower()
        hits = [rl for kw, rl in _FAKE_RED_LINES.items() if kw in low]
        return json.dumps({"violations": [
            {"rl_id": rl, "explanation": "matches", "confidence": 0.9} for rl in hits]})
    if "PRIOR APPROVAL" in user:                          # precedent assessment
        tpi = "Technology Professional Indemnity" in user.split("PRIOR APPROVAL", 1)[1]
        return json.dumps({
            "lob_match": tpi, "similarity_score": 0.7 if tpi else 0.2,
            "scope_verdict": "NARROWER", "relevant": tpi,
            "relevance_note": "same LOB" if tpi else "different LOB", "caution": "own merits",
        })
    return "{}"


@pytest.fixture
def fake_llm(monkeypatch):
    from src import llm_client
    monkeypatch.setattr(llm_client, "chat", fake_chat)
    monkeypatch.setattr(llm_client, "is_configured", lambda: True)
    monkeypatch.setattr(llm_client, "model_name", lambda: "fake-model")
    return fake_chat
