from __future__ import annotations


def final_memory_score(
    *,
    vector_similarity: float,
    importance_score: float,
    confidence_score: float,
    recency_score: float = 0.0,
) -> float:
    """Blend retrieval signals into one stable ranking score."""

    return (
        0.70 * vector_similarity
        + 0.15 * importance_score
        + 0.10 * confidence_score
        + 0.05 * recency_score
    )
