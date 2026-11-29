"""Fetch job postings from a company's public Greenhouse job board."""

import logging
import sys

import httpx

from ingestion.models import Job
from ingestion.text import html_to_text

logger = logging.getLogger(__name__)

API_URL = "https://boards-api.greenhouse.io/v1/boards/{board}/jobs"
TIMEOUT_SECONDS = 30.0


def fetch_raw_jobs(board: str, client: httpx.Client) -> list[dict]:
    """Download the raw job list for one company. Returns [] if the board doesn't exist."""
    url = API_URL.format(board=board)
    response = client.get(url, params={"content": "true"}, timeout=TIMEOUT_SECONDS)
    if response.status_code == 404:
        logger.warning("Greenhouse board '%s' not found, skipping", board)
        return []
    response.raise_for_status()  # any other error (500, 429, ...) stops loudly
    return response.json().get("jobs", [])


def to_job(raw: dict, board: str) -> Job:
    """Convert one Greenhouse job (their format) into our Job model."""
    location = (raw.get("location") or {}).get("name")
    # Greenhouse has no remote/on-site field, so we only mark the clear case.
    workplace_type = "remote" if location and "remote" in location.lower() else None
    return Job(
        source="greenhouse",
        source_id=str(raw["id"]),
        company=raw.get("company_name") or board,
        title=raw["title"].strip(),
        location=location,
        workplace_type=workplace_type,
        url=raw["absolute_url"],
        description=html_to_text(raw.get("content")),
        departments=[d["name"] for d in raw.get("departments") or []],
        posted_at=raw.get("first_published"),
        updated_at=raw.get("updated_at"),
    )


def fetch_jobs(board: str, client: httpx.Client) -> list[Job]:
    """Fetch and convert all jobs for one company, skipping any malformed record."""
    jobs: list[Job] = []
    for raw in fetch_raw_jobs(board, client):
        try:
            jobs.append(to_job(raw, board))
        except (KeyError, ValueError) as error:
            logger.warning("Skipping malformed job %s: %s", raw.get("id"), error)
    return jobs


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    board_name = sys.argv[1] if len(sys.argv) > 1 else "stripe"
    with httpx.Client() as http:
        results = fetch_jobs(board_name, http)
    print(f"Fetched {len(results)} jobs from '{board_name}'")
    if results:
        first = results[0]
        print(f"\nFirst job: {first.title} | {first.company} | {first.location}")
        print(f"Posted: {first.posted_at}  Updated: {first.updated_at}")
        print(f"URL: {first.url}")
        print(f"Description (first 300 chars):\n{first.description[:300]}")
