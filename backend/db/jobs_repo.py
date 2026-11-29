"""Save jobs to the database and keep their status up to date."""

from dataclasses import dataclass
from datetime import datetime

import psycopg

from ingestion.models import Job

UPSERT_SQL = """
INSERT INTO jobs (
    uid, source, source_id, company, title, location, workplace_type, url,
    description, departments, posted_at, updated_at, content_hash,
    first_seen_at, last_seen_at, is_active
) VALUES (
    %(uid)s, %(source)s, %(source_id)s, %(company)s, %(title)s, %(location)s,
    %(workplace_type)s, %(url)s, %(description)s, %(departments)s, %(posted_at)s,
    %(updated_at)s, %(content_hash)s, %(seen_at)s, %(seen_at)s, TRUE
)
ON CONFLICT (uid) DO UPDATE SET
    company        = EXCLUDED.company,
    title          = EXCLUDED.title,
    location       = EXCLUDED.location,
    workplace_type = EXCLUDED.workplace_type,
    url            = EXCLUDED.url,
    description    = EXCLUDED.description,
    departments    = EXCLUDED.departments,
    posted_at      = EXCLUDED.posted_at,
    updated_at     = EXCLUDED.updated_at,
    last_seen_at   = EXCLUDED.last_seen_at,
    is_active      = TRUE,
    -- Text changed? Clear the old embedding so it gets re-embedded.
    embedding      = CASE WHEN jobs.content_hash = EXCLUDED.content_hash
                          THEN jobs.embedding ELSE NULL END,
    content_hash   = EXCLUDED.content_hash
"""


def job_to_row(job: Job, seen_at: datetime) -> dict:
    """Turn a Job into the named parameters UPSERT_SQL expects."""
    row = job.model_dump()
    row.update(uid=job.uid, content_hash=job.content_hash, seen_at=seen_at)
    return row


def upsert_jobs(connection: psycopg.Connection, jobs: list[Job], seen_at: datetime) -> None:
    """Insert new jobs and update existing ones, in one transaction."""
    rows = [job_to_row(job, seen_at) for job in jobs]
    with connection.cursor() as cursor:
        cursor.executemany(UPSERT_SQL, rows)


def deactivate_missing(
    connection: psycopg.Connection, companies: list[str], seen_at: datetime
) -> int:
    """Mark jobs inactive if their company was fetched but the job wasn't in it.

    Only companies that were fetched successfully are passed in. If a company's API
    failed, we don't know which of its jobs closed, so we leave them alone.
    """
    cursor = connection.execute(
        "UPDATE jobs SET is_active = FALSE "
        "WHERE company = ANY(%s) AND last_seen_at < %s AND is_active",
        (companies, seen_at),
    )
    return cursor.rowcount


def count_jobs(connection: psycopg.Connection) -> dict[str, int]:
    """Summary numbers for a quick health check."""
    total, active, embedded = connection.execute(
        "SELECT count(*), count(*) FILTER (WHERE is_active), "
        "count(*) FILTER (WHERE embedding IS NOT NULL) FROM jobs"
    ).fetchone()
    return {"total": total, "active": active, "embedded": embedded}


@dataclass
class JobToEmbed:
    uid: str
    text_fields: dict  # the arguments for embeddings.job_text.build_job_text


def fetch_jobs_to_embed(connection: psycopg.Connection, limit: int) -> list[JobToEmbed]:
    """Active jobs that still need an embedding (new, or text changed)."""
    rows = connection.execute(
        "SELECT uid, title, company, location, workplace_type, departments, description "
        "FROM jobs WHERE is_active AND embedding IS NULL ORDER BY uid LIMIT %s",
        (limit,),
    ).fetchall()
    return [
        JobToEmbed(
            uid=uid,
            text_fields={
                "title": title,
                "company": company,
                "location": location,
                "workplace_type": workplace_type,
                "departments": departments,
                "description": description,
            },
        )
        for uid, title, company, location, workplace_type, departments, description in rows
    ]


def save_embeddings(connection: psycopg.Connection, items: list[tuple[str, list[float]]]) -> None:
    """Store each job's embedding vector."""
    with connection.cursor() as cursor:
        cursor.executemany(
            "UPDATE jobs SET embedding = %s::vector WHERE uid = %s",
            [(vector, uid) for uid, vector in items],
        )
