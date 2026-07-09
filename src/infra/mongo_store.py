"""
MongoDB — document storage for parsed clauses and findings reports.
Uses pymongo against a real MongoDB instance (Docker locally, or any
MongoDB / Azure Cosmos DB for MongoDB endpoint in production).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pymongo import MongoClient

from src.config import MONGO_URI, MONGO_DB

_client: MongoClient | None = None


def _db():
    global _client
    if _client is None:
        _client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
    return _client[MONGO_DB]


def save_parsed(submission_ref: str, payload: dict[str, Any]) -> None:
    _db().parsed_documents.replace_one(
        {"_id": submission_ref},
        {"_id": submission_ref, "parsed_at": datetime.now(timezone.utc), **payload},
        upsert=True,
    )


def save_findings(submission_ref: str, report: dict[str, Any]) -> None:
    _db().findings_reports.replace_one(
        {"_id": submission_ref},
        {"_id": submission_ref, "generated_at": datetime.now(timezone.utc), **report},
        upsert=True,
    )


def get_findings(submission_ref: str) -> dict[str, Any] | None:
    return _db().findings_reports.find_one({"_id": submission_ref})
