"""Parsing the sample submission and alternative input formats."""
from __future__ import annotations

from src import config
from src.document_parser import parse_all, parse_red_lines, parse_schedule


def test_sample_submission_parses():
    s = parse_all(config.DOCS)
    assert s.inferred_lob == "Technology Professional Indemnity"
    assert s.schedule["Broker Reference"] == "AF-UK-PI-44291"
    assert len(s.broker_clauses) == 9 and len(s.standard_clauses) == 9
    assert [r.id for r in s.red_lines] == [f"RL-0{i}" for i in range(1, 7)]
    assert {p.reference for p in s.prior_approvals} == {"ORION-UK-TPI-2024-118", "HELIX-UK-DO-2023-041"}
    assert {d["role"] for d in s.source_documents} >= {"broker", "endorsement", "standard", "red_lines"}


def test_red_lines_from_csv(tmp_path):
    p = tmp_path / "rl.csv"
    p.write_text("RedLineID,Category,Narrative Statement,Region,Line of Business\n"
                 "RL-01,Territory,No US jurisdiction,UK,Tech PI\n", encoding="utf-8")
    (rl,) = parse_red_lines(p)
    assert rl.id == "RL-01" and rl.statement == "No US jurisdiction"


def test_red_lines_from_text(tmp_path):
    p = tmp_path / "rl.txt"
    p.write_text("Our red lines\nRL-01: No US jurisdiction.\nRL 02 – Defence costs must erode the limit.\n",
                 encoding="utf-8")
    assert [r.id for r in parse_red_lines(p)] == ["RL-01", "RL-02"]


def test_schedule_from_text(tmp_path):
    p = tmp_path / "schedule.txt"
    p.write_text("Insured: Acme Ltd\nBroker Reference | REF-1\n", encoding="utf-8")
    assert parse_schedule(p) == {"Insured": "Acme Ltd", "Broker Reference": "REF-1"}
