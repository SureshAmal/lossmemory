from __future__ import annotations

import hashlib
import random

from django.conf import settings


class EmbeddingService:
    """Creates embeddings with Gemini, falling back to deterministic local vectors.

    The fallback keeps local development and tests usable without a Google API key.
    Production deployments should set GOOGLE_API_KEY and MEMORY_EMBEDDING_MODEL.
    """

    def embed_query(self, text: str) -> list[float]:
        return self.embed_text(text, task_type="RETRIEVAL_QUERY")

    def embed_document(self, text: str) -> list[float]:
        return self.embed_text(text, task_type="RETRIEVAL_DOCUMENT")

    def embed_text(self, text: str, *, task_type: str) -> list[float]:
        if settings.GOOGLE_API_KEY:
            return self._embed_with_gemini(text, task_type=task_type)
        return self._deterministic_embedding(text)

    def _embed_with_gemini(self, text: str, *, task_type: str) -> list[float]:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=settings.GOOGLE_API_KEY)
        response = client.models.embed_content(
            model=settings.MEMORY_EMBEDDING_MODEL,
            contents=text,
            config=types.EmbedContentConfig(
                task_type=task_type,
                output_dimensionality=settings.MEMORY_EMBEDDING_DIMENSIONS,
            ),
        )
        if not response.embeddings or response.embeddings[0].values is None:
            raise RuntimeError("Gemini embedding response did not include embedding values")
        return list(response.embeddings[0].values)

    def _deterministic_embedding(self, text: str) -> list[float]:
        seed = int(hashlib.sha256(text.encode("utf-8")).hexdigest()[:16], 16)
        rng = random.Random(seed)
        return [
            rng.uniform(-1.0, 1.0) for _ in range(settings.MEMORY_EMBEDDING_DIMENSIONS)
        ]
