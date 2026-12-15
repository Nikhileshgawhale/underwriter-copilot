"""
Local web app: upload a submission, review it, see the findings in the console.

    uvicorn src.api:app --port 8000          # or: docker compose up
    open http://localhost:8000

Endpoints
    GET  /api/health              is an LLM configured? is Tesseract installed?
    POST /api/reviews             multipart upload → {"job_id"}; the review runs in the background
    GET  /api/reviews/{job_id}    {"status", "stage", "progress", "report" | "error"}
    POST /api/ocr                 one file → extracted text + how it was read (handy for checking scans)
    GET  /                        the Angular review console (built into angular-ui/dist)

Uploads are written to a temporary folder for the duration of the review and
deleted afterwards. Nothing is stored server-side beyond the in-memory job.
"""
from __future__ import annotations

import os
import shutil
import tempfile
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from src import llm_client
from src.document_parser import parse_documents
from src.ocr import OCRUnavailable, SUPPORTED_EXTS, extract_text, tesseract_available
from src.review import run_review

MAX_FILE_MB = int(os.getenv("MAX_UPLOAD_MB", "25"))
MAX_FILES = 20
JOB_TTL_SEC = 60 * 60          # forget finished jobs after an hour

UI_DIR = Path(os.getenv(
    "UI_DIR",
    Path(__file__).parent.parent / "angular-ui" / "dist" / "underwriter-copilot" / "browser",
))

app = FastAPI(title="Underwriter Copilot", version="1.0")

_jobs: dict[str, dict] = {}
_jobs_lock = threading.Lock()


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _save(upload: UploadFile, folder: Path, allowed: set[str]) -> Path:
    name = Path(upload.filename or "upload").name
    ext = Path(name).suffix.lower()
    if ext not in allowed:
        raise HTTPException(400, f"{name}: unsupported file type '{ext}'. Allowed: {', '.join(sorted(allowed))}")
    sub = folder / uuid.uuid4().hex[:8]          # own subfolder: keeps the real file name
    sub.mkdir()
    dest = sub / name
    size = 0
    with dest.open("wb") as out:
        while chunk := upload.file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_FILE_MB * 1024 * 1024:
                raise HTTPException(413, f"{name} is larger than {MAX_FILE_MB} MB")
            out.write(chunk)
    return dest


def _prune_jobs() -> None:
    cutoff = time.time() - JOB_TTL_SEC
    with _jobs_lock:
        for jid in [j for j, v in _jobs.items() if v.get("finished_at", time.time()) < cutoff]:
            _jobs.pop(jid, None)


def _update(job_id: str, **fields) -> None:
    with _jobs_lock:
        _jobs[job_id].update(fields)


def _run_job(job_id: str, folder: Path, files: dict) -> None:
    try:
        _update(job_id, status="running", stage="parse",
                stage_label="Reading documents (OCR for scanned pages)", progress=0.03)
        submission = parse_documents(**files)
        _update(job_id, source_documents=submission.source_documents)

        def on_stage(key: str, label: str, frac: float) -> None:
            _update(job_id, stage=key, stage_label=label, progress=frac)

        report = run_review(submission, submission_ref=f"UPLOAD-{job_id[:6].upper()}", on_stage=on_stage)
        _update(job_id, status="done", report=report, progress=1.0, finished_at=time.time())
    except (OCRUnavailable, ValueError) as e:
        _update(job_id, status="error", error=str(e), finished_at=time.time())
    except Exception as e:  # surface the reason to the UI, keep the trace in the server log
        traceback.print_exc()
        _update(job_id, status="error", error=f"{type(e).__name__}: {e}", finished_at=time.time())
    finally:
        shutil.rmtree(folder, ignore_errors=True)


# ─────────────────────────────────────────────────────────────────────────────
# API
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/api/health")
def health() -> dict:
    return {
        "ok": True,
        "llm_configured": llm_client.is_configured(),
        "model": llm_client.model_name(),
        "ocr_available": tesseract_available(),
        "supported_types": sorted(SUPPORTED_EXTS),
        "max_upload_mb": MAX_FILE_MB,
    }


@app.post("/api/reviews", status_code=202)
def create_review(
    broker: List[UploadFile] = File(..., description="Broker base wording first, then endorsements"),
    standard: List[UploadFile] = File(..., description="Insurer standard wording(s)"),
    red_lines: UploadFile = File(..., description=".xlsx / .csv / document of red lines"),
    priors: Optional[List[UploadFile]] = File(None, description="Prior approval records"),
    schedule: Optional[UploadFile] = File(None, description="Submission schedule"),
) -> dict:
    if not llm_client.is_configured():
        raise HTTPException(503, "No LLM configured. Set OPENAI_API_KEY (or OPENAI_BASE_URL for a local "
                                 "model, or Azure OpenAI settings) in .env and restart.")
    priors = [p for p in (priors or []) if p.filename]
    if schedule is not None and not schedule.filename:
        schedule = None
    if len(broker) + len(standard) + len(priors) + 2 > MAX_FILES:
        raise HTTPException(400, f"At most {MAX_FILES} files per review")

    _prune_jobs()
    folder = Path(tempfile.mkdtemp(prefix="uwc-"))
    try:
        wording = SUPPORTED_EXTS - {".xlsx", ".csv"}
        files = {
            "broker": [_save(f, folder, wording) for f in broker],
            "standard": [_save(f, folder, wording) for f in standard],
            "red_lines": _save(red_lines, folder, SUPPORTED_EXTS),
            "priors": [_save(f, folder, wording) for f in priors],
            "schedule": _save(schedule, folder, wording) if schedule else None,
        }
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise

    job_id = uuid.uuid4().hex
    with _jobs_lock:
        _jobs[job_id] = {"status": "queued", "stage": "queued", "stage_label": "Queued",
                         "progress": 0.0, "created_at": time.time()}
    threading.Thread(target=_run_job, args=(job_id, folder, files), daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/reviews/{job_id}")
def get_review(job_id: str) -> dict:
    with _jobs_lock:
        job = _jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "Unknown or expired review")
        return {"job_id": job_id, **{k: v for k, v in job.items() if k not in ("created_at", "finished_at")}}


@app.post("/api/ocr")
def ocr(file: UploadFile = File(...)) -> dict:
    folder = Path(tempfile.mkdtemp(prefix="uwc-ocr-"))
    try:
        path = _save(file, folder, SUPPORTED_EXTS - {".xlsx", ".csv"})
        try:
            ext = extract_text(path)
        except OCRUnavailable as e:
            raise HTTPException(503, str(e))
        return {"name": Path(file.filename or "").name, **ext.summary(), "text": ext.text}
    finally:
        shutil.rmtree(folder, ignore_errors=True)


# ─────────────────────────────────────────────────────────────────────────────
# Review console (static Angular build)
# ─────────────────────────────────────────────────────────────────────────────

if UI_DIR.exists():
    @app.get("/{path:path}", include_in_schema=False)
    def ui(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        target = (UI_DIR / path).resolve()
        if path and target.is_file() and UI_DIR.resolve() in target.parents:
            return FileResponse(target)
        return FileResponse(UI_DIR / "index.html")
else:
    @app.get("/", include_in_schema=False)
    def no_ui() -> dict:
        return {"message": "API is running. Build the console (cd angular-ui && npm run build) "
                           "or use `docker compose up` to get the UI at this address."}
