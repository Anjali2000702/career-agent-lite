"""Recompute duplicate and ghost flags for all jobs.

Run with:  python -m cleaning.run
"""

from collections import Counter
from datetime import UTC, datetime

from cleaning.flags import GHOST_IF_FLAGS, compute_flags
from db.connection import get_connection
from db.flags_repo import fetch_job_facts, save_flags


def run_cleaning(connection) -> dict:
    """Compute and save flags. Returns summary numbers."""
    facts = fetch_job_facts(connection)
    flags = compute_flags(facts, now=datetime.now(UTC))
    save_flags(connection, flags)
    connection.commit()
    counts = Counter(flag for f in flags.values() for flag in f.ghost_flags)
    return {
        "active_jobs": len(flags),
        "duplicates": sum(1 for f in flags.values() if f.duplicate_of),
        "likely_ghosts": sum(1 for f in flags.values() if len(f.ghost_flags) >= GHOST_IF_FLAGS),
        "flags": dict(counts),
    }


def main() -> None:
    with get_connection(register_vectors=False) as connection:
        summary = run_cleaning(connection)
    print(f"Checked {summary['active_jobs']} active jobs")
    print(f"  duplicates hidden:   {summary['duplicates']}")
    print(f"  likely ghost jobs:   {summary['likely_ghosts']} (2+ signals)")
    for flag, count in sorted(summary["flags"].items()):
        print(f"  flag {flag:12} {count}")


if __name__ == "__main__":
    main()
