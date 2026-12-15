"""Evidence quotes must appear verbatim in the source, or confidence is capped."""
from __future__ import annotations

from src.clause_comparator import ClauseDiff, UNVERIFIED_CONFIDENCE_CAP, quote_in_source, verify_evidence
from src.document_parser import Clause

SRC = ("This Policy automatically includes cover for any Claim arising out of: "
       "(a) unauthorised access to systems; (b) privacy breach or failure to protect personal data.")


def test_quote_matching():
    assert quote_in_source("automatically includes cover for any Claim", SRC)
    assert quote_in_source("AUTOMATICALLY   includes\ncover", SRC)                    # case / whitespace
    assert quote_in_source("This Policy automatically includes cover ... privacy breach", SRC)  # elided
    assert quote_in_source("“unauthorised access to systems”", SRC)        # curly quotes
    assert not quote_in_source("cover applies worldwide", SRC)
    assert not quote_in_source("", SRC)


def _diff(quote: str, conf: float = 0.95) -> ClauseDiff:
    broker = Clause("8", "CYBER", SRC, "broker_base")
    std = Clause("8", "CYBER", "No cyber cover unless endorsed.", "standard")
    return ClauseDiff("F-001", broker, std, "BROADENED", "s", quote, "No cyber cover", "RED_LINE", conf)


def test_verified_quote_keeps_confidence():
    d = verify_evidence(_diff("automatically includes cover"))
    assert d.evidence_verified and d.confidence == 0.95


def test_unverified_quote_caps_confidence():
    d = verify_evidence(_diff("covers all cyber losses worldwide"))
    assert not d.evidence_verified
    assert d.confidence == UNVERIFIED_CONFIDENCE_CAP
