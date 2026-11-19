"""Content-addressed JSON vector cache. Never silently reuse a different config."""
from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
from pathlib import Path

from patent_agent.embedding_client import EmbeddingClient, EmbeddingClientError
from patent_agent.errors import CacheError


def cached_embeddings(client: EmbeddingClient, texts: list[str], path: Path,
                      generation_config: dict, *, batch_size: int = 16) -> list[list[float]]:
    try:
        return _cached_embeddings(client, texts, path, generation_config, batch_size=batch_size)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise CacheError(str(exc)) from exc


def _cached_embeddings(client, texts, path, generation_config, *, batch_size):
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    config = {"schema_version": 1, "model": client.model,
              "dimension": client.expected_dimension, "base_url": client.base_url,
              "encoding_format": "float", "generation": generation_config}
    entries = {}
    if path.exists():
        cache = json.loads(path.read_text(encoding="utf-8"))
        if cache.get("configuration") != config:
            raise ValueError("Embedding cache configuration mismatch; use a new cache path")
        entries = cache["vectors_by_text_sha256"]
    def validate(vector):
        if (not isinstance(vector, list) or len(vector) != client.expected_dimension
            or not all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in vector)
            or not any(vector)):
            raise ValueError("Invalid cached or generated embedding")
    for vector in entries.values():
        validate(vector)
    keys = [hashlib.sha256(text.encode("utf-8")).hexdigest() for text in texts]
    missing = dict((key, text) for key, text in zip(keys, texts) if key not in entries)
    items = list(missing.items())
    for start in range(0, len(items), batch_size):
        batch = items[start:start + batch_size]
        try:
            vectors = client.embed_many([text for _, text in batch])
            if not isinstance(vectors, list) or len(vectors) != len(batch):
                raise EmbeddingClientError("Embedding batch size mismatch")
            for (key, _), vector in zip(batch, vectors, strict=True):
                validate(vector)
                entries[key] = vector
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            raise EmbeddingClientError("Invalid embedding service response") from exc
    if missing:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Atomic replacement prevents interrupted writes from corrupting the cache.
        name = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
                name = stream.name
                json.dump({"configuration": config, "vectors_by_text_sha256": entries}, stream, allow_nan=False)
            os.replace(name, path)
        finally:
            if name and os.path.exists(name):
                os.unlink(name)
    return [entries[key] for key in keys]
