"""End-to-end review over the sample submission (fake LLM), in-process and via the API."""
from __future__ import annotations

import functools
import time

from fastapi.testclient import TestClient

from src import config, llm_client
from src.document_parser import parse_all
from src.review import run_review
from tests.conftest import SAMPLES, fake_chat


def test_review_report_shape(fake_llm):
    report = run_review(parse_all(config.DOCS))
    findings = report["findings"]
    assert len(findings) == 7                                  # 9 clauses minus 2 equivalent
    assert findings[0]["severity"] == "RED_LINE"               # red lines sorted first
    assert {"RL-01", "RL-03", "RL-04", "RL-05", "RL-06", "RL-02"} <= {
        rl for f in findings for rl in f["red_line_ids"]}
    assert all(f["evidence_verified"] for f in findings)
    refs = {p["ref"]: p for p in report["precedents"]}
    assert refs["ORION-UK-TPI-2024-118"]["relevant"] is True
    assert refs["HELIX-UK-DO-2023-041"]["relevant"] is False
    assert report["source_documents"] and report["run"]["model"] == "fake-model"


def test_hallucinated_evidence_is_flagged(fake_llm, monkeypatch):
    monkeypatch.setattr(llm_client, "chat", functools.partial(fake_chat, hallucinate=True))
    report = run_review(parse_all(config.DOCS))
    assert report["run"]["unverified_evidence"] == len(report["findings"])
    assert all(f["confidence"] <= 0.5 for f in report["findings"])


def test_api_upload_flow(fake_llm):
    from src.api import app
    client = TestClient(app)
    assert client.get("/api/health").json()["llm_configured"] is True

    def f(field, name):
        return (field, (name, (SAMPLES / name).read_bytes()))

    r = client.post("/api/reviews", files=[
        f("broker", "02_broker_wording.docx"),
        f("broker", "03_endorsement_acquired_entities.docx"),
        f("standard", "05_standard_wording.docx"),
        f("red_lines", "06_red_lines.xlsx"),
        f("priors", "07_prior_approval_orion.docx"),
        f("schedule", "01_schedule.docx"),
    ])
    assert r.status_code == 202, r.text
    job_id = r.json()["job_id"]
    for _ in range(100):
        job = client.get(f"/api/reviews/{job_id}").json()
        if job["status"] in ("done", "error"):
            break
        time.sleep(0.05)
    assert job["status"] == "done", job.get("error")
    assert job["report"]["submission"]["insured"] == "BrightWave Digital Solutions Ltd"
    assert len(job["report"]["findings"]) == 6                 # no cyber endorsement uploaded


def test_api_rejects_bad_file_type(fake_llm):
    from src.api import app
    r = TestClient(app).post("/api/reviews", files=[
        ("broker", ("x.exe", b"MZ")), ("standard", ("s.txt", b"1. A\nb")), ("red_lines", ("r.txt", b"RL-01: x"))])
    assert r.status_code == 400
