"""Data passed between the matching steps."""

from dataclasses import dataclass


@dataclass
class Candidate:
    """A job that came back from search, plus how well it scored in each search."""

    uid: str
    title: str
    company: str
    location: str | None
    workplace_type: str | None
    url: str
    description: str
    vector_distance: float | None = None  # semantic search: smaller = closer in meaning
    keyword_score: float | None = None  # keyword search: bigger = better match
    vector_rank: int | None = None  # 1 = best semantic match
    keyword_rank: int | None = None  # 1 = best keyword match
    fused_score: float = 0.0  # combined score from both rankings


@dataclass
class Exclusion:
    """A job we set aside, and why (shown to the user, like Elip does)."""

    candidate: Candidate
    reason: str
