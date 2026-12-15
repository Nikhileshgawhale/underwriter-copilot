"""
Thin wrapper around Azure OpenAI / OpenAI API.
Requires a real LLM provider — there is no demo fallback.
"""
from __future__ import annotations

import os
import time
from typing import Any, Dict, List

from src.config import (
    AZURE_OPENAI_API_KEY, AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_VERSION,
    CHAT_DEPLOYMENT, EMBED_DEPLOYMENT, OPENAI_API_KEY, OPENAI_BASE_URL,
    OPENAI_CHAT_MODEL, OPENAI_EMBED_MODEL,
    AZURE_INFERENCE_ENDPOINT, AZURE_INFERENCE_API_KEY, AZURE_INFERENCE_CHAT_DEPLOYMENT,
    AZURE_INFERENCE_EMBED_DEPLOYMENT,
)

# Minimum seconds between LLM calls — throttles to stay under free-tier rate
# limits (set LLM_MIN_INTERVAL_SEC in .env; 0 disables for paid quota).
_MIN_INTERVAL = float(os.getenv("LLM_MIN_INTERVAL_SEC", "0"))
_last_call_ts = 0.0


def _throttle() -> None:
    global _last_call_ts
    if _MIN_INTERVAL <= 0:
        return
    wait = _MIN_INTERVAL - (time.time() - _last_call_ts)
    if wait > 0:
        time.sleep(wait)
    _last_call_ts = time.time()


def _get_client():
    """Return (client, chat_model, embed_model). embed_model is None when the
    provider has no embedding deployment configured."""
    from openai import AzureOpenAI, OpenAI

    # Azure OpenAI Service (production target)
    if AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY:
        return AzureOpenAI(
            azure_endpoint=AZURE_OPENAI_ENDPOINT,
            api_key=AZURE_OPENAI_API_KEY,
            api_version=AZURE_OPENAI_API_VERSION,
        ), CHAT_DEPLOYMENT, EMBED_DEPLOYMENT

    # Azure AI Foundry serverless (OpenAI-compatible /openai/v1 endpoint)
    if AZURE_INFERENCE_ENDPOINT and AZURE_INFERENCE_API_KEY:
        return OpenAI(
            base_url=AZURE_INFERENCE_ENDPOINT,
            api_key=AZURE_INFERENCE_API_KEY,
        ), AZURE_INFERENCE_CHAT_DEPLOYMENT, (AZURE_INFERENCE_EMBED_DEPLOYMENT or None)

    # Standard OpenAI, or an OpenAI-compatible local server (Ollama etc.)
    if OPENAI_API_KEY or OPENAI_BASE_URL:
        client = OpenAI(api_key=OPENAI_API_KEY or "not-needed", base_url=OPENAI_BASE_URL or None)
        return client, OPENAI_CHAT_MODEL, OPENAI_EMBED_MODEL

    raise RuntimeError(
        "No LLM provider configured. Set OPENAI_API_KEY (or OPENAI_BASE_URL for a "
        "local model, or AZURE_OPENAI_ENDPOINT/_API_KEY) in .env."
    )


def is_configured() -> bool:
    """True when some LLM provider is configured."""
    try:
        _get_client()
        return True
    except Exception:
        return False


def model_name() -> str:
    try:
        return _get_client()[1]
    except Exception:
        return ""


def chat(
    system: str,
    user: str,
    json_mode: bool = False,
    temperature: float = 0.1,
) -> str:
    """Call the LLM; return string content."""
    client, model, _ = _get_client()

    kwargs: Dict[str, Any] = {}
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}

    # Retry with exponential backoff on rate limits (free-tier deployments
    # have low requests-per-minute caps).
    from openai import RateLimitError, APIError
    attempts = 10
    delay = 10.0
    for attempt in range(attempts):
        _throttle()
        try:
            resp = client.chat.completions.create(
                model=model,
                temperature=temperature,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user",   "content": user},
                ],
                **kwargs,
            )
            return resp.choices[0].message.content or ""
        except RateLimitError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay)
            delay = min(delay * 1.7, 90)
        except APIError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay)
    return ""


def embed(texts: List[str]) -> List[List[float]]:
    """Return embeddings for a list of texts."""
    client, _, embed_model = _get_client()
    if embed_model is None:
        raise RuntimeError(
            "The configured chat provider has no embedding deployment. "
            "Set AZURE_OPENAI_* with AZURE_EMBED_DEPLOYMENT to enable vector search."
        )
    _throttle()
    resp = client.embeddings.create(model=embed_model, input=texts)
    return [item.embedding for item in resp.data]
