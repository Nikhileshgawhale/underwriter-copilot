"""
Azure AI Search — vector + hybrid search over prior approvals (precedents).

Uses the official azure-search-documents SDK. Requires a real Azure AI Search
service (the free tier is sufficient): set AZURE_SEARCH_ENDPOINT and
AZURE_SEARCH_API_KEY. The index is created on first use with a vector field.
"""
from __future__ import annotations

from typing import Any

# Azure SDK imports live inside the functions so the lite app runs without them.

from src.config import (
    AZURE_SEARCH_ENDPOINT, AZURE_SEARCH_API_KEY, AZURE_SEARCH_INDEX, EMBED_DIM,
)


def is_configured() -> bool:
    """True when a real Azure AI Search service is available."""
    return bool(AZURE_SEARCH_ENDPOINT and AZURE_SEARCH_API_KEY)


def _require():
    from azure.core.credentials import AzureKeyCredential
    if not is_configured():
        raise RuntimeError(
            "Azure AI Search is not configured. Set AZURE_SEARCH_ENDPOINT and "
            "AZURE_SEARCH_API_KEY in .env (free-tier service is sufficient)."
        )
    return AzureKeyCredential(AZURE_SEARCH_API_KEY)


def ensure_index() -> None:
    from azure.search.documents.indexes import SearchIndexClient
    from azure.search.documents.indexes.models import (
        SearchIndex, SimpleField, SearchableField, SearchField,
        SearchFieldDataType, VectorSearch, VectorSearchProfile, HnswAlgorithmConfiguration,
    )
    cred = _require()
    client = SearchIndexClient(AZURE_SEARCH_ENDPOINT, cred)
    fields = [
        SimpleField(name="ref", type=SearchFieldDataType.String, key=True),
        SearchableField(name="text", type=SearchFieldDataType.String),
        SimpleField(name="lob", type=SearchFieldDataType.String, filterable=True),
        SimpleField(name="scope", type=SearchFieldDataType.String),
        SearchField(
            name="vector",
            type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
            searchable=True, vector_search_dimensions=EMBED_DIM,
            vector_search_profile_name="hnsw-profile",
        ),
    ]
    vs = VectorSearch(
        algorithms=[HnswAlgorithmConfiguration(name="hnsw")],
        profiles=[VectorSearchProfile(name="hnsw-profile", algorithm_configuration_name="hnsw")],
    )
    client.create_or_update_index(SearchIndex(name=AZURE_SEARCH_INDEX, fields=fields, vector_search=vs))


def upload_precedents(docs: list[dict[str, Any]]) -> None:
    from azure.search.documents import SearchClient
    cred = _require()
    client = SearchClient(AZURE_SEARCH_ENDPOINT, AZURE_SEARCH_INDEX, cred)
    client.upload_documents(documents=docs)


def hybrid_search(query_text: str, query_vector: list[float], k: int = 5) -> list[dict[str, Any]]:
    """Hybrid search: BM25 keyword + vector similarity, fused by Azure AI Search."""
    from azure.search.documents import SearchClient
    from azure.search.documents.models import VectorizedQuery
    cred = _require()
    client = SearchClient(AZURE_SEARCH_ENDPOINT, AZURE_SEARCH_INDEX, cred)
    vq = VectorizedQuery(vector=query_vector, k_nearest_neighbors=k, fields="vector")
    results = client.search(search_text=query_text, vector_queries=[vq], top=k)
    out = []
    for r in results:
        out.append({
            "ref": r["ref"], "lob": r.get("lob"), "scope": r.get("scope"),
            "text": r.get("text"), "score": r.get("@search.score"),
        })
    return out
