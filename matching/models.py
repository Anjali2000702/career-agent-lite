"""Data passed between the matching steps."""

from dataclasses import dataclass, field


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
    ghost_flags: list[str] = field(default_factory=list)  # from cleaning/flags.py
    days_open: int | None = None

    @property
    def warnings(self) -> list[str]:
        """Ghost signals in plain words, shown next to a recommendation."""
        from cleaning.flags import describe_flag

        return [describe_flag(flag, self.days_open) for flag in self.ghost_flags]


@dataclass
class Exclusion:
    """A job we set aside, and why (shown to the user, like Elip does)."""

    candidate: Candidate
    reason: str
