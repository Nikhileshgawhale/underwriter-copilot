"""
Configuration for the AI-Assisted Policy Wording Review system.

Runs on the real production technology stack:
  Azure OpenAI · Azure AI Search · MongoDB · Azure Blob · Azure SQL · Kafka

Local development points each endpoint at a real instance of that technology
(Docker: Kafka, Mongo, SQL Server, Azurite). Production points the same
clients at the managed Azure service — no code change.

Two ways to run:
  * lite (default for the web app and `python -m src.main`): parsing, OCR and
    every LLM stage run in-process; only an LLM key is required.
  * full stack (`python -m src.pipeline`): additionally uses Blob, Kafka,
    MongoDB, Azure SQL and Azure AI Search.
Every stage calls a real LLM — there is no canned / deterministic fallback.
"""
import os
import pathlib

# Load credentials from a local .env file if present (never committed).
try:
    from dotenv import load_dotenv
    load_dotenv(pathlib.Path(__file__).parent.parent / ".env")
except ImportError:
    pass

# ── Azure OpenAI ──────────────────────────────────────────────────────────────
AZURE_OPENAI_ENDPOINT    = os.getenv("AZURE_OPENAI_ENDPOINT", "")
AZURE_OPENAI_API_KEY     = os.getenv("AZURE_OPENAI_API_KEY", "")
AZURE_OPENAI_API_VERSION = os.getenv("AZURE_OPENAI_API_VERSION", "2024-08-01-preview")
CHAT_DEPLOYMENT          = os.getenv("AZURE_CHAT_DEPLOYMENT",  "gpt-4o")
EMBED_DEPLOYMENT         = os.getenv("AZURE_EMBED_DEPLOYMENT", "text-embedding-3-large")

# Azure AI Foundry serverless (OpenAI-compatible) — alternative chat provider
AZURE_INFERENCE_ENDPOINT        = os.getenv("AZURE_INFERENCE_ENDPOINT", "")
AZURE_INFERENCE_API_KEY         = os.getenv("AZURE_INFERENCE_API_KEY", "")
AZURE_INFERENCE_CHAT_DEPLOYMENT = os.getenv("AZURE_INFERENCE_CHAT_DEPLOYMENT", "")
AZURE_INFERENCE_EMBED_DEPLOYMENT = os.getenv("AZURE_INFERENCE_EMBED_DEPLOYMENT", "")

# Standard OpenAI — or any OpenAI-compatible server (Ollama, LM Studio, vLLM)
# via OPENAI_BASE_URL, e.g. http://localhost:11434/v1 for Ollama.
OPENAI_API_KEY      = os.getenv("OPENAI_API_KEY", "")
OPENAI_BASE_URL     = os.getenv("OPENAI_BASE_URL", "")
OPENAI_CHAT_MODEL   = os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini")
OPENAI_EMBED_MODEL  = os.getenv("OPENAI_EMBED_MODEL", "text-embedding-3-large")

# ── Azure AI Search (vector + hybrid search for precedents) ───────────────────
AZURE_SEARCH_ENDPOINT  = os.getenv("AZURE_SEARCH_ENDPOINT", "")
AZURE_SEARCH_API_KEY   = os.getenv("AZURE_SEARCH_API_KEY", "")
AZURE_SEARCH_INDEX     = os.getenv("AZURE_SEARCH_INDEX", "prior-approvals")
EMBED_DIM              = int(os.getenv("EMBED_DIM", "3072"))  # text-embedding-3-large

# ── Azure Blob Storage (source documents) ─────────────────────────────────────
# Default connection string is Azurite's well-known dev account.
AZURE_BLOB_CONNECTION_STRING = os.getenv(
    "AZURE_BLOB_CONNECTION_STRING",
    "DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;"
    "AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/"
    "K1SZFPTOtr/KBHBeksoGMGw==;BlobEndpoint=http://localhost:10000/devstoreaccount1;",
)
BLOB_CONTAINER = os.getenv("BLOB_CONTAINER", "submissions")

# ── MongoDB (parsed clauses + findings reports) ───────────────────────────────
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB  = os.getenv("MONGO_DB", "policy_review")

# ── Azure SQL / SQL Server (audit trail + relational data) ────────────────────
SQL_SERVER   = os.getenv("SQL_SERVER", "localhost")
SQL_PORT     = int(os.getenv("SQL_PORT", "1433"))
SQL_DATABASE = os.getenv("SQL_DATABASE", "policy_review")
SQL_USER     = os.getenv("SQL_USER", "sa")
SQL_PASSWORD = os.getenv("SQL_PASSWORD", "Review_Local_2026!")

# ── Apache Kafka (event streaming between services) ───────────────────────────
KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "localhost:9092")
TOPIC_INGESTED   = "documents.ingested"
TOPIC_COMPARED   = "clauses.compared"
TOPIC_REDLINES   = "redlines.detected"
TOPIC_PRECEDENTS = "precedents.retrieved"
TOPIC_FINDINGS   = "findings.assembled"

# ── Document paths ────────────────────────────────────────────────────────────
BASE_DIR = pathlib.Path(__file__).parent.parent

# The original case-study documents are private and git-ignored. If they are
# present in the repo root they are used; otherwise the pipeline falls back to
# the synthetic sample submission in samples/ (regenerate with
# `python samples/build_samples.py`). Set DOCS_DIR to point at your own set
# (same filenames as samples/).
_PRIVATE_DOCS = {
    "submission_schedule":     BASE_DIR / "01_Submission_Schedule.docx",
    "broker_base_wording":     BASE_DIR / "02_Broker_Base_Wording.docx",
    "endorsement_01":          BASE_DIR / "03_Endorsement_01_AcquiredEntities.docx",
    "endorsement_04":          BASE_DIR / "04_Endorsement_04_CyberMedia.docx",
    "standard_wording":        BASE_DIR / "05_Standard_Wording_UK_TechPI.docx",
    "red_lines":               BASE_DIR / "06_Red_Lines_UK_TechPI.xlsx",
    "prior_approval_orion":    BASE_DIR / "07_Prior_Approval_Orion.docx",
    "prior_approval_helix":    BASE_DIR / "08_Prior_Approval_Helix.docx",
}

_SAMPLES_DIR = pathlib.Path(os.getenv("DOCS_DIR", BASE_DIR / "samples"))
_SAMPLE_DOCS = {
    "submission_schedule":     _SAMPLES_DIR / "01_schedule.docx",
    "broker_base_wording":     _SAMPLES_DIR / "02_broker_wording.docx",
    "endorsement_01":          _SAMPLES_DIR / "03_endorsement_acquired_entities.docx",
    "endorsement_04":          _SAMPLES_DIR / "04_endorsement_cyber_media.docx",
    "standard_wording":        _SAMPLES_DIR / "05_standard_wording.docx",
    "red_lines":               _SAMPLES_DIR / "06_red_lines.xlsx",
    "prior_approval_orion":    _SAMPLES_DIR / "07_prior_approval_orion.docx",
    "prior_approval_helix":    _SAMPLES_DIR / "08_prior_approval_helix.docx",
}

DOCS = (
    _PRIVATE_DOCS
    if not os.getenv("DOCS_DIR") and all(p.exists() for p in _PRIVATE_DOCS.values())
    else _SAMPLE_DOCS
)
