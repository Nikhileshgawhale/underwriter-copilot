"""
Azure SQL / SQL Server — relational audit trail.

Stores an immutable record of every model interaction: the prompt sent, the
raw output, the stage, and (later) the underwriter's decision. This satisfies
the brief's "maintain an audit trail of data, prompts, and outputs" constraint.

Uses pymssql against a real SQL Server engine (Docker locally; the same driver
and T-SQL work against Azure SQL Database).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import pymssql

from src.config import SQL_SERVER, SQL_PORT, SQL_DATABASE, SQL_USER, SQL_PASSWORD


def _connect(database: str | None = None):
    return pymssql.connect(
        server=SQL_SERVER, port=str(SQL_PORT),
        user=SQL_USER, password=SQL_PASSWORD,
        database=database or SQL_DATABASE,
        autocommit=True,
    )


def init_schema() -> None:
    """Create the database and audit table if they do not yet exist."""
    master = _connect(database="master")
    cur = master.cursor()
    cur.execute(
        f"IF DB_ID('{SQL_DATABASE}') IS NULL CREATE DATABASE [{SQL_DATABASE}]"
    )
    cur.close()
    master.close()

    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        """
        IF OBJECT_ID('dbo.audit_log', 'U') IS NULL
        CREATE TABLE dbo.audit_log (
            id             BIGINT IDENTITY PRIMARY KEY,
            ts             DATETIME2 NOT NULL,
            submission_ref NVARCHAR(128) NOT NULL,
            stage          NVARCHAR(64)  NOT NULL,
            model          NVARCHAR(128) NULL,
            prompt         NVARCHAR(MAX) NULL,
            output         NVARCHAR(MAX) NULL,
            meta           NVARCHAR(MAX) NULL
        )
        """
    )
    cur.close()
    conn.close()


def log(submission_ref: str, stage: str, *, model: str | None = None,
        prompt: str | None = None, output: str | None = None,
        meta: dict[str, Any] | None = None) -> None:
    conn = _connect()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO dbo.audit_log (ts, submission_ref, stage, model, prompt, output, meta) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (datetime.now(timezone.utc), submission_ref, stage, model,
         prompt, output, json.dumps(meta) if meta else None),
    )
    cur.close()
    conn.close()
