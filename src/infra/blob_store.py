"""
Azure Blob Storage — source document file storage.

Uses the official azure-storage-blob SDK. The default connection string points
at Azurite (Microsoft's Blob emulator) for local dev; set
AZURE_BLOB_CONNECTION_STRING to a real storage account to run against Azure.
"""
from __future__ import annotations

from pathlib import Path

from azure.storage.blob import BlobServiceClient

from src.config import AZURE_BLOB_CONNECTION_STRING, BLOB_CONTAINER


def _container():
    svc = BlobServiceClient.from_connection_string(AZURE_BLOB_CONNECTION_STRING)
    container = svc.get_container_client(BLOB_CONTAINER)
    try:
        container.create_container()
    except Exception:
        pass  # already exists
    return container


def upload_submission(docs: dict[str, Path]) -> dict[str, str]:
    """Upload every source document; return {logical_name: blob_url}."""
    container = _container()
    urls: dict[str, str] = {}
    for name, path in docs.items():
        blob_name = f"{name}/{Path(path).name}"
        blob = container.get_blob_client(blob_name)
        with open(path, "rb") as fh:
            blob.upload_blob(fh, overwrite=True)
        urls[name] = blob.url
    return urls


def download(blob_name: str) -> bytes:
    return _container().get_blob_client(blob_name).download_blob().readall()
