"""Fetch jobs from every company in companies.toml, keep tech roles, save them.

Run with:  python -m ingestion.run              (saves to the database)
           python -m ingestion.run --json-only  (saves to data/raw/jobs.json instead)
"""

import argparse
import json
import logging
import time
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import httpx

from ingestion import greenhouse, lever
from ingestion.filters import is_tech_role
from ingestion.models import Job

logger = logging.getLogger(__name__)

COMPANIES_FILE = Path(__file__).parent / "companies.toml"
JSON_FILE = Path("data/raw/jobs.json")
FETCHERS = {"greenhouse": greenhouse.fetch_jobs, "lever": lever.fetch_jobs}


def load_companies(path: Path = COMPANIES_FILE) -> list[dict]:
    """Read the list of companies from the TOML config file."""
    with path.open("rb") as file:  # tomllib requires binary mode
        return tomllib.load(file)["company"]


def collect_jobs(companies: list[dict], client: httpx.Client) -> tuple[list[Job], list[str]]:
    """Fetch every company. Returns (tech jobs, names of companies that failed)."""
    jobs_by_uid: dict[str, Job] = {}
    failed: list[str] = []

    for company in companies:
        fetch = FETCHERS[company["source"]]
        try:
            fetched = fetch(company["board"], client)
        except httpx.HTTPError as error:
            # One company being down shouldn't stop the whole run.
            logger.error("Failed to fetch %s: %s", company["name"], error)
            failed.append(company["name"])
            continue

        tech = [job for job in fetched if is_tech_role(job.title)]
        for job in tech:
            job.company = company["name"]  # use our clean display name
            jobs_by_uid[job.uid] = job  # same uid twice -> stored once
        logger.info("%-12s %4d jobs, %4d tech", company["name"], len(fetched), len(tech))

    return list(jobs_by_uid.values()), failed


def save_json(jobs: list[Job], path: Path = JSON_FILE) -> None:
    """Write jobs to a JSON file so we can inspect them by hand."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = [job.model_dump(mode="json") for job in jobs]
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def save_to_database(jobs: list[Job], fetched_companies: list[str], seen_at: datetime) -> None:
    """Upsert jobs, mark vanished ones inactive, and print a summary."""
    # Imported here so --json-only works without a database configured.
    from db.connection import get_connection
    from db.jobs_repo import count_jobs, deactivate_missing, upsert_jobs

    with get_connection() as connection:
        upsert_jobs(connection, jobs, seen_at)
        closed = deactivate_missing(connection, fetched_companies, seen_at)
        connection.commit()  # both changes are saved together, or neither is
        counts = count_jobs(connection)

    print(f"Marked {closed} jobs inactive (no longer listed)")
    print(
        f"Database now has {counts['total']} jobs: "
        f"{counts['active']} active, {counts['embedded']} embedded"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch tech jobs from job-board APIs.")
    parser.add_argument("--json-only", action="store_true", help="save to JSON, skip database")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # hide one line per request

    start = time.perf_counter()
    seen_at = datetime.now(UTC)
    companies = load_companies()
    with httpx.Client() as client:
        jobs, failed = collect_jobs(companies, client)
    fetched = [c["name"] for c in companies if c["name"] not in failed]
    print(f"\nKept {len(jobs)} tech jobs from {len(fetched)} companies")
    if failed:
        print(f"Failed: {', '.join(failed)}")

    if args.json_only:
        save_json(jobs)
        print(f"Saved to {JSON_FILE}")
    else:
        save_to_database(jobs, fetched, seen_at)
    print(f"Done in {time.perf_counter() - start:.1f}s")


if __name__ == "__main__":
    main()
