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
        connection.execute("DROP TABLE IF EXISTS jobs")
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
