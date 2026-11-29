"""Combine the two searches into one ranking, then keep the list diverse."""

from collections import Counter

from matching.models import Candidate

RRF_K = 60  # standard constant for reciprocal rank fusion


def assign_ranks(candidates: list[Candidate]) -> None:
    """Rank 1 = best, separately for semantic and keyword results."""
    by_vector = sorted(
        (c for c in candidates if c.vector_distance is not None), key=lambda c: c.vector_distance
    )
    for rank, candidate in enumerate(by_vector, start=1):
        candidate.vector_rank = rank
    by_keyword = sorted(
        (c for c in candidates if c.keyword_score is not None), key=lambda c: -c.keyword_score
    )
    for rank, candidate in enumerate(by_keyword, start=1):
        candidate.keyword_rank = rank


def fuse(candidates: list[Candidate]) -> list[Candidate]:
    """Reciprocal Rank Fusion: score = 1/(60 + rank) for each search a job appears in.

    Uses ranks, not raw scores, because cosine distances and ts_rank scores are on
    completely different scales and can't be added directly.
    """
    assign_ranks(candidates)
    for candidate in candidates:
        score = 0.0
        if candidate.vector_rank is not None:
            score += 1 / (RRF_K + candidate.vector_rank)
        if candidate.keyword_rank is not None:
            score += 1 / (RRF_K + candidate.keyword_rank)
        candidate.fused_score = score
    return sorted(candidates, key=lambda c: c.fused_score, reverse=True)


def diversify(ranked: list[Candidate], limit: int, per_company: int = 2) -> list[Candidate]:
    """Take the best `limit` jobs, at most `per_company` from any one company.

    Without this, one company's shared boilerplate can fill the whole list.
    If there aren't enough companies, we top up with the next best jobs.
    """
    chosen: list[Candidate] = []
    skipped: list[Candidate] = []
    per_company_count: Counter[str] = Counter()
    for candidate in ranked:
        if per_company_count[candidate.company] < per_company:
            chosen.append(candidate)
            per_company_count[candidate.company] += 1
        else:
            skipped.append(candidate)
        if len(chosen) == limit:
            return chosen
    return chosen + skipped[: limit - len(chosen)]
