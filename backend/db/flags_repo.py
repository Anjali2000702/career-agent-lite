"""Read the facts the cleaning rules need, and save the flags back."""

import psycopg

from cleaning.flags import JobFacts, JobFlags


def fetch_job_facts(connection: psycopg.Connection) -> list[JobFacts]:
    rows = connection.execute(
        "SELECT uid, company, title, location, description, posted_at, first_seen_at, "
        "last_seen_at, is_active FROM jobs"
    ).fetchall()
    return [JobFacts(*row) for row in rows]


def save_flags(connection: psycopg.Connection, flags: dict[str, JobFlags]) -> None:
    """Write flags for active jobs; clear them on inactive ones."""
    connection.execute(
        "UPDATE jobs SET duplicate_of = NULL, duplicate_count = 1, ghost_flags = '{}' "
        "WHERE NOT is_active"
    )
    with connection.cursor() as cursor:
        cursor.executemany(
            "UPDATE jobs SET duplicate_of = %s, duplicate_count = %s, ghost_flags = %s "
            "WHERE uid = %s",
            [(f.duplicate_of, f.duplicate_count, f.ghost_flags, uid) for uid, f in flags.items()],
        )
