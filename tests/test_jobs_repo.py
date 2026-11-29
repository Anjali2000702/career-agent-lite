"""Database tests. They need a throwaway Postgres with pgvector.

They run in CI (GitHub Actions starts a temporary Postgres for them) and are
skipped on your laptop unless TEST_DATABASE_URL is set.
"""

import os
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from pgvector.psycopg import register_vector

from db.init_db import init_db
from db.jobs_repo import count_jobs, deactivate_missing, upsert_jobs
from ingestion.models import Job

TEST_DB_URL = os.getenv("TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL not set")

RUN_1 = datetime(2026, 11, 1, tzinfo=UTC)
RUN_2 = RUN_1 + timedelta(days=1)


@pytest.fixture
def db():
    """A fresh, empty jobs table for each test."""
    # Safety: these tests DROP the table, so never point them at the real database.
    assert "neon.tech" not in TEST_DB_URL, "TEST_DATABASE_URL must not be the Neon database"
    with psycopg.connect(TEST_DB_URL) as connection:
        connection.execute("DROP TABLE IF EXISTS jobs, users, recommendation_cache")
        init_db(connection)
        register_vector(connection)
        yield connection


def make_job(source_id="1", company="Acme", description="Build APIs."):
    return Job(
        source="greenhouse",
        source_id=source_id,
        company=company,
        title="Backend Engineer",
        url=f"https://acme.example/{source_id}",
        description=description,
    )


def test_inserts_new_jobs(db):
    upsert_jobs(db, [make_job("1"), make_job("2")], RUN_1)
    assert count_jobs(db) == {"total": 2, "active": 2, "embedded": 0}


def test_second_run_updates_last_seen_but_keeps_first_seen(db):
    upsert_jobs(db, [make_job()], RUN_1)
    upsert_jobs(db, [make_job()], RUN_2)
    first, last = db.execute("SELECT first_seen_at, last_seen_at FROM jobs").fetchone()
    assert (first, last) == (RUN_1, RUN_2)
    assert count_jobs(db)["total"] == 1  # updated, not duplicated


def test_embedding_kept_when_text_unchanged_and_cleared_when_edited(db):
    upsert_jobs(db, [make_job()], RUN_1)
    db.execute("UPDATE jobs SET embedding = %s", ([0.1] * 768,))

    upsert_jobs(db, [make_job()], RUN_2)  # same text
    assert count_jobs(db)["embedded"] == 1

    upsert_jobs(db, [make_job(description="Build APIs and train models.")], RUN_2)
    assert count_jobs(db)["embedded"] == 0  # text changed -> needs a new embedding


def test_deactivates_only_missing_jobs_of_fetched_companies(db):
    upsert_jobs(db, [make_job("1"), make_job("2"), make_job("3", company="Other")], RUN_1)

    # Run 2: Acme was fetched and job 2 is gone; "Other" failed to fetch.
    upsert_jobs(db, [make_job("1")], RUN_2)
    closed = deactivate_missing(db, ["Acme"], RUN_2)

    assert closed == 1
    active = db.execute("SELECT uid FROM jobs WHERE is_active ORDER BY uid").fetchall()
    assert [uid for (uid,) in active] == ["greenhouse:1", "greenhouse:3"]


def test_keyword_search_column_is_filled_automatically(db):
    upsert_jobs(db, [make_job(description="Kubernetes and Go microservices.")], RUN_1)
    found = db.execute(
        "SELECT count(*) FROM jobs WHERE search_tsv @@ plainto_tsquery('english', %s)",
        ("kubernetes",),
    ).fetchone()[0]
    assert found == 1


def test_fetch_and_save_embeddings(db):
    from db.jobs_repo import fetch_jobs_to_embed, save_embeddings

    upsert_jobs(db, [make_job("1"), make_job("2")], RUN_1)
    rows = fetch_jobs_to_embed(db, limit=10)
    assert [row.uid for row in rows] == ["greenhouse:1", "greenhouse:2"]
    assert rows[0].text_fields["title"] == "Backend Engineer"

    save_embeddings(db, [("greenhouse:1", [0.5] * 768)])
    assert [row.uid for row in fetch_jobs_to_embed(db, limit=10)] == ["greenhouse:2"]
    assert count_jobs(db)["embedded"] == 1


def test_embedding_loop_never_waits_inside_an_open_transaction(db):
    """Regression test: Neon kills transactions left idle during slow API calls."""
    from psycopg.pq import TransactionStatus

    from embeddings.embed_jobs import embed_pending_jobs
    from embeddings.gemini import TokenBudget

    upsert_jobs(db, [make_job(str(n)) for n in range(25)], RUN_1)
    db.commit()
    statuses = []

    def fake_embed(texts):
        statuses.append(db.info.transaction_status)
        return [[1.0] + [0.0] * 767 for _ in texts]

    done = embed_pending_jobs(db, fake_embed, TokenBudget(10**9), limit=None)

    assert done == 25
    assert statuses and all(s == TransactionStatus.IDLE for s in statuses)
    assert count_jobs(db)["embedded"] == 25


def test_embedding_loop_stops_cleanly_on_quota(db):
    from embeddings.embed_jobs import embed_pending_jobs
    from embeddings.gemini import QuotaExhaustedError, TokenBudget

    upsert_jobs(db, [make_job(str(n)) for n in range(25)], RUN_1)
    db.commit()
    calls = []

    def embed_then_quota(texts):
        calls.append(len(texts))
        if len(calls) > 1:
            raise QuotaExhaustedError("daily quota")
        return [[1.0] + [0.0] * 767 for _ in texts]

    done = embed_pending_jobs(db, embed_then_quota, TokenBudget(10**9))

    assert done == 20  # first batch saved, second stopped by the quota
    assert count_jobs(db)["embedded"] == 20


def test_user_preferences_round_trip(db):
    from db.users_repo import load_preferences, save_preferences
    from memory.models import Dealbreaker, Preferences

    assert load_preferences(db, "anjali") == Preferences()  # new user: empty

    prefs = Preferences(
        locations=["Bengaluru"],
        dealbreakers=[Dealbreaker(kind="keyword", value="fintech", reason="no fintech")],
        summary="ML roles in Bengaluru, no fintech.",
    )
    save_preferences(db, "anjali", prefs)
    save_preferences(db, "anjali", prefs.model_copy(update={"locations": ["Pune"]}))

    loaded = load_preferences(db, "anjali")
    assert loaded.locations == ["Pune"]  # second save updated the same row
    assert loaded.dealbreakers[0].value == "fintech"


def _unit_vector(index: int) -> list[float]:
    vector = [0.0] * 768
    vector[index % 768] = 1.0
    vector[(index * 7 + 3) % 768] += 0.5
    return vector


def test_hybrid_search_returns_full_pool_and_both_scores(db):
    from matching.retrieve import search_candidates

    jobs = [make_job(str(n), description=f"Role number {n}.") for n in range(300)]
    jobs[5] = make_job("5", description="Work on LLM agents and retrieval.")
    upsert_jobs(db, jobs, RUN_1)
    from db.jobs_repo import save_embeddings

    save_embeddings(db, [(f"greenhouse:{n}", _unit_vector(n)) for n in range(300)])
    db.commit()

    found = search_candidates(db, _unit_vector(5), "agents", pool=150)

    with_vector = [c for c in found if c.vector_distance is not None]
    assert len(with_vector) == 150  # the full pool comes back
    best = min(with_vector, key=lambda c: c.vector_distance)
    assert best.uid == "greenhouse:5"
    assert [c.uid for c in found if c.keyword_score] == ["greenhouse:5"]


def test_find_matches_end_to_end(db):
    from db.jobs_repo import save_embeddings
    from matching.pipeline import find_matches
    from memory.models import Dealbreaker, Preferences

    jobs = [
        make_job("1", company="Acme", description="LLM agents in Gurugram."),
        make_job("2", company="Coinco", description="Crypto exchange agents."),
    ]
    upsert_jobs(db, jobs, RUN_1)
    save_embeddings(db, [("greenhouse:1", _unit_vector(1)), ("greenhouse:2", _unit_vector(2))])
    db.commit()
    prefs = Preferences(
        interests=["agents"],
        dealbreakers=[Dealbreaker(kind="keyword", value="crypto", reason="no crypto")],
        summary="Agent work.",
    )

    result = find_matches(db, prefs, embed_query=lambda text: _unit_vector(1))

    assert [c.uid for c in result.shortlist] == ["greenhouse:1"]
    assert result.excluded[0].reason == "mentions crypto (no crypto)"
    assert result.searched == 2
