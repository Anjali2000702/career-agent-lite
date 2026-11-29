"""The nightly refresh: fetch jobs -> embed new/changed ones -> recompute flags.

Run with:  python -m pipeline.daily
GitHub Actions runs this on a schedule (see .github/workflows/daily.yml, added at deploy).
Each stage is safe to re-run, so a failed night just catches up the next night.
"""

import logging
import time
from datetime import UTC, datetime

import httpx

from cleaning.run import run_cleaning
from db.connection import get_connection
from embeddings.embed_jobs import embed_pending_jobs
from embeddings.gemini import TokenBudget, embed_texts, get_client
from ingestion.run import collect_jobs, load_companies, save_to_database

logger = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("google_genai").setLevel(logging.WARNING)
    start = time.perf_counter()

    print("== 1/3 Fetch jobs ==")
    seen_at = datetime.now(UTC)
    companies = load_companies()
    with httpx.Client() as http:
        jobs, failed = collect_jobs(companies, http)
    fetched = [c["name"] for c in companies if c["name"] not in failed]
    print(f"Kept {len(jobs)} tech jobs from {len(fetched)} companies")
    if failed:
        print(f"Failed: {', '.join(failed)}")
    save_to_database(jobs, fetched, seen_at)

    print("\n== 2/3 Embed new or changed jobs ==")
    client = get_client()
    with get_connection() as connection:
        done = embed_pending_jobs(
            connection,
            lambda texts: embed_texts(client, texts, task_type="RETRIEVAL_DOCUMENT"),
            TokenBudget(25_000),
        )
    print(f"Embedded {done} jobs")

    print("\n== 3/3 Duplicate and ghost flags ==")
    with get_connection(register_vectors=False) as connection:
        summary = run_cleaning(connection)
    print(f"Duplicates hidden: {summary['duplicates']}, likely ghosts: {summary['likely_ghosts']}")
    print(f"\nDaily refresh done in {time.perf_counter() - start:.0f}s")


if __name__ == "__main__":
    main()
