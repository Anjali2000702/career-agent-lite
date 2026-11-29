"""Hybrid search: semantic (embeddings) + keyword (full-text) in one query."""

import re

import psycopg

from matching.models import Candidate
from memory.models import Preferences

POOL_SIZE = 200  # how many results to take from each search before rules and ranking

# Words that appear in almost every job title or description, so they don't help find
# *which* job fits. Keeping them would make keyword search match everything.
GENERIC_WORDS = {
    "engineer", "engineering", "developer", "role", "roles", "job", "jobs", "intern",
    "internship", "senior", "junior", "work", "team", "and", "or", "the", "a", "an",
    "in", "of", "for", "with", "to",
}  # fmt: skip

SEARCH_SQL = """
WITH vector_hits AS (
    SELECT uid, embedding <=> %(query_vector)s::vector AS distance
    FROM jobs
    WHERE is_active AND embedding IS NOT NULL AND duplicate_of IS NULL
    ORDER BY embedding <=> %(query_vector)s::vector
    LIMIT %(pool)s
),
keyword_hits AS (
    SELECT uid, ts_rank(search_tsv, to_tsquery('english', %(keyword_query)s)) AS score
    FROM jobs
    WHERE is_active AND duplicate_of IS NULL AND %(keyword_query)s <> ''
      AND search_tsv @@ to_tsquery('english', %(keyword_query)s)
    ORDER BY score DESC
    LIMIT %(pool)s
)
SELECT j.uid, j.title, j.company, j.location, j.workplace_type, j.url, j.description,
       v.distance, k.score, j.ghost_flags,
       EXTRACT(DAY FROM now() - COALESCE(j.posted_at, j.first_seen_at))::int AS days_open
FROM jobs j
LEFT JOIN vector_hits v ON v.uid = j.uid
LEFT JOIN keyword_hits k ON k.uid = j.uid
WHERE v.uid IS NOT NULL OR k.uid IS NOT NULL
"""


def build_query_text(prefs: Preferences) -> str:
    """What the user wants, written as text to embed (as a RETRIEVAL_QUERY)."""
    parts = []
    if prefs.target_roles:
        parts.append(f"Roles: {', '.join(prefs.target_roles)}")
    if prefs.seniority:
        parts.append(f"Level: {', '.join(prefs.seniority)}")
    if prefs.interests:
        parts.append(f"Interested in: {', '.join(prefs.interests)}")
    if prefs.skills:
        parts.append(f"Skills: {', '.join(prefs.skills)}")
    if prefs.summary:
        parts.append(prefs.summary)
    return "\n".join(parts)


def build_keyword_query(prefs: Preferences) -> str:
    """A Postgres full-text query like 'ml | backend | llms | agents | search'.

    '|' means OR: a job matches if it contains any of the words. Words are reduced to
    letters and digits so user text can never break the query syntax.
    """
    words: list[str] = []
    for phrase in prefs.target_roles + prefs.interests + prefs.skills:
        for word in re.findall(r"[a-z0-9]+", phrase.lower()):
            if word not in GENERIC_WORDS and word not in words:
                words.append(word)
    return " | ".join(words)


def search_candidates(
    connection: psycopg.Connection,
    query_vector: list[float],
    keyword_query: str,
    pool: int = POOL_SIZE,
) -> list[Candidate]:
    """Run both searches and return every job that either one found."""
    # When Postgres uses the HNSW index, it returns at most `hnsw.ef_search` rows
    # (default 40), with no error. Asking for 200 would quietly give 40. Filters are
    # applied after the index, so they can cut the count further; ours (is_active,
    # has embedding) keeps nearly every row, so raising ef_search is enough here.
    # SET LOCAL lasts only until this transaction ends, so a pooled connection doesn't
    # carry the setting to whoever borrows it next.
    connection.execute(f"SET LOCAL hnsw.ef_search = {int(max(pool, 40))}")
    rows = connection.execute(
        SEARCH_SQL,
        {"query_vector": query_vector, "keyword_query": keyword_query, "pool": pool},
    ).fetchall()
    return [
        Candidate(
            uid=uid,
            title=title,
            company=company,
            location=location,
            workplace_type=workplace_type,
            url=url,
            description=description,
            vector_distance=distance,
            keyword_score=score,
            ghost_flags=list(flags or []),
            days_open=days_open,
        )
        for (
            uid, title, company, location, workplace_type, url, description,
            distance, score, flags, days_open,
        ) in rows
    ]  # fmt: skip
