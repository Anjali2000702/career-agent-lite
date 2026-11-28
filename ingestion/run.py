"""Fetch jobs from every company in companies.toml, keep tech roles, save them."""

import json
import logging
import time
import tomllib
from pathlib import Path

import httpx

from ingestion import greenhouse, lever
from ingestion.filters import is_tech_role
from ingestion.models import Job

logger = logging.getLogger(__name__)

COMPANIES_FILE = Path(__file__).parent / "companies.toml"
OUTPUT_FILE = Path("data/raw/jobs.json")  # temporary, until we have a database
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


def save_jobs(jobs: list[Job], path: Path = OUTPUT_FILE) -> None:
    """Write jobs to a JSON file so we can inspect them."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = [job.model_dump(mode="json") for job in jobs]
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # hide one line per request

    start = time.perf_counter()
    companies = load_companies()
    with httpx.Client() as client:
        jobs, failed = collect_jobs(companies, client)
    save_jobs(jobs)

    seconds = time.perf_counter() - start
    print(f"\nKept {len(jobs)} tech jobs from {len(companies) - len(failed)} companies")
    print(f"Saved to {OUTPUT_FILE} in {seconds:.1f}s")
    if failed:
        print(f"Failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
