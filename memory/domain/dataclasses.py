from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class RetrievalCandidate:
    id: UUID
    content: str
    type: str
    scope: str
    score: float
    importance_score: float
    confidence_score: float
