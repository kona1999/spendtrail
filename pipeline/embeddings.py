"""
Embeddings provider for RAG (T035).

Anthropic has no embeddings API, so semantic retrieval uses Voyage AI — Anthropic's
recommended embeddings partner. `voyage-3.5-lite` is cheap (~$0.02/MTok) and outputs
1024-dim vectors, matching the `vector(1024)` column in migration 007.

The whole feature is a graceful no-op when VOYAGE_API_KEY is unset (mirrors the Sentry
pattern): callers check `is_enabled()` first, and chat falls back to aggregate-only
context. Set RAG_ENABLED=false to disable even when a key is present.
"""

import os

EMBED_MODEL = "voyage-3.5-lite"
EMBED_DIM = 1024

_client = None


def is_enabled() -> bool:
    """True when an embeddings key is configured and RAG isn't explicitly disabled."""
    if os.getenv("RAG_ENABLED", "true").strip().lower() in {"0", "false", "no", "off"}:
        return False
    return bool(os.getenv("VOYAGE_API_KEY"))


def _get_client():
    global _client
    if _client is None:
        api_key = os.getenv("VOYAGE_API_KEY")
        if not api_key:
            raise RuntimeError("VOYAGE_API_KEY is not set")
        import voyageai  # imported lazily so the package is optional in dev/CI

        _client = voyageai.Client(api_key=api_key)
    return _client


def embed_documents(texts: list[str]) -> list[list[float]]:
    """Embed corpus documents (transactions). Returns one vector per input text."""
    if not texts:
        return []
    result = _get_client().embed(
        texts, model=EMBED_MODEL, input_type="document", output_dimension=EMBED_DIM
    )
    return result.embeddings


def embed_query(text: str) -> list[float]:
    """Embed a single search query (the user's question)."""
    result = _get_client().embed(
        [text], model=EMBED_MODEL, input_type="query", output_dimension=EMBED_DIM
    )
    return result.embeddings[0]
