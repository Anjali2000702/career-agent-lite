"""The full matching pipeline: search -> rules -> fuse -> diversify."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

import psycopg

from matching.models import Candidate, Exclusion
from matching.rank import diversify, fuse
from matching.retrieve import build_keyword_query, build_query_text, search_candidates
from matching.rules import exclusion_reason
from memory.models import Preferences

SHORTLIST_SIZE = 20  # how many go on to the LLM for final judging (next step)


@dataclass
class MatchResult:
    shortlist: list[Candidate]
    excluded: list[Exclusion] = field(default_factory=list)
    searched: int = 0

    def exclusion_summary(self) -> list[tuple[str, int]]:
        """Most common reasons first, e.g. [('too senior ...', 120), ...]."""
        reasons = Counter(_reason_group(e.reason) for e in self.excluded)
        return reasons.most_common()


def _reason_group(reason: str) -> str:
    """Group similar reasons: 'location X is not...' and 'location Y is not...' -> one line."""
    if reason.startswith("location "):
        return "location not in your preferred places"
    if reason.startswith("remote only within"):
        return "remote, but only within another country"
    if reason.startswith("likely ghost listing"):
        return "likely ghost listing (2+ warning signs)"
    return reason


def find_matches(
    connection: psycopg.Connection,
    prefs: Preferences,
    embed_query: Callable[[str], list[float]],
    shortlist_size: int = SHORTLIST_SIZE,
) -> MatchResult:
    query_vector = embed_query(build_query_text(prefs))
    candidates = search_candidates(connection, query_vector, build_keyword_query(prefs))
    connection.commit()  # reads done: don't keep a transaction open

    kept, excluded = [], []
    for candidate in candidates:
        reason = exclusion_reason(prefs, candidate)
        if reason:
            excluded.append(Exclusion(candidate, reason))
        else:
            kept.append(candidate)

    shortlist = diversify(fuse(kept), limit=shortlist_size)
    return MatchResult(shortlist=shortlist, excluded=excluded, searched=len(candidates))
