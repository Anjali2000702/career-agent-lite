"""Fetch job postings from a company's public Lever job board."""

import logging
import sys
from datetime import UTC, datetime

import httpx

from ingestion.models import Job
from ingestion.text import html_to_text

logger = logging.getLogger(__name__)

API_URL = "https://api.lever.co/v0/postings/{board}"
TIMEOUT_SECONDS = 30.0


def fetch_raw_jobs(board: str, client: httpx.Client) -> list[dict]:
    """Download the raw job list for one company. Returns [] if the board doesn't exist."""
    url = API_URL.format(board=board)
    response = client.get(url, params={"mode": "json"}, timeout=TIMEOUT_SECONDS)
    if response.status_code == 404:
        logger.warning("Lever board '%s' not found, skipping", board)
        return []
    response.raise_for_status()
    return response.json()  # Lever returns a plain list, not {"jobs": [...]}


def build_description(raw: dict) -> str:
    """Lever splits a description into parts; join them in reading order."""
    parts = [raw.get("descriptionPlain") or ""]
    for section in raw.get("lists") or []:
        heading = (section.get("text") or "").strip()
        body = html_to_text(section.get("content"))
        parts.append(f"{heading}\n{body}" if heading else body)
    parts.append(raw.get("additionalPlain") or "")
    return "\n\n".join(part.strip() for part in parts if part and part.strip())


def ms_to_datetime(ms: int | None) -> datetime | None:
    """Lever sends dates as milliseconds since 1 Jan 1970 (UTC)."""
    if ms is None:
        return None
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


def to_job(raw: dict, board: str, company: str | None = None) -> Job:
    """Convert one Lever job (their format) into our Job model."""
    categories = raw.get("categories") or {}
    locations = categories.get("allLocations") or [categories.get("location")]
    location = ", ".join(loc for loc in locations if loc) or None
    departments = [categories[key] for key in ("department", "team") if categories.get(key)]
    return Job(
        source="lever",
        source_id=raw["id"],
        company=company or board.title(),  # Lever doesn't send the company name
        title=raw["text"].strip(),
        location=location,
        workplace_type=raw.get("workplaceType") or None,
        url=raw["hostedUrl"],
        description=build_description(raw),
        departments=departments,
        posted_at=ms_to_datetime(raw.get("createdAt")),
        updated_at=None,  # Lever's public API has no "last edited" date
    )


def fetch_jobs(board: str, client: httpx.Client, company: str | None = None) -> list[Job]:
    """Fetch and convert all jobs for one company, skipping any malformed record."""
    jobs: list[Job] = []
    for raw in fetch_raw_jobs(board, client):
        try:
            jobs.append(to_job(raw, board, company))
        except (KeyError, ValueError, TypeError) as error:
            logger.warning("Skipping malformed job %s: %s", raw.get("id"), error)
    return jobs


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    board_name = sys.argv[1] if len(sys.argv) > 1 else "cred"
    with httpx.Client() as http:
        results = fetch_jobs(board_name, http)
    print(f"Fetched {len(results)} jobs from '{board_name}'")
    if results:
        first = results[0]
        print(f"\nFirst job: {first.title} | {first.company} | {first.location}")
        print(f"Workplace: {first.workplace_type}  Posted: {first.posted_at}")
        print(f"Departments: {first.departments}")
        print(f"URL: {first.url}")
        print(f"Description (first 400 chars):\n{first.description[:400]}")
