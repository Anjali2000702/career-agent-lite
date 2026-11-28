from datetime import datetime

import httpx
import pytest

from ingestion import greenhouse

PATH = "/v1/boards/acme/jobs"


def raw_job(**overrides):
    job = {
        "id": 101,
        "title": "  Backend Engineer ",
        "company_name": "Acme",
        "location": {"name": "Remote - India"},
        "absolute_url": "https://acme.example/jobs/101",
        "content": "&lt;p&gt;Build APIs.&lt;/p&gt;",
        "departments": [{"name": "Engineering"}],
        "first_published": "2026-10-01T09:00:00-04:00",
        "updated_at": "2026-11-01T09:00:00-04:00",
    }
    job.update(overrides)
    return job


def test_converts_greenhouse_job(fake_client):
    client = fake_client({PATH: (200, {"jobs": [raw_job()]})})
    [job] = greenhouse.fetch_jobs("acme", client)

    assert job.uid == "greenhouse:101"
    assert job.title == "Backend Engineer"  # surrounding spaces removed
    assert job.workplace_type == "remote"  # inferred from "Remote" in location
    assert job.description == "Build APIs."
    assert job.departments == ["Engineering"]
    assert isinstance(job.posted_at, datetime)


def test_office_location_leaves_workplace_unknown(fake_client):
    client = fake_client({PATH: (200, {"jobs": [raw_job(location={"name": "Bengaluru"})]})})
    [job] = greenhouse.fetch_jobs("acme", client)
    assert job.workplace_type is None


def test_missing_board_returns_empty_list(fake_client):
    assert greenhouse.fetch_jobs("acme", fake_client({})) == []


def test_server_error_is_raised(fake_client):
    client = fake_client({PATH: (500, {"error": "down"})})
    with pytest.raises(httpx.HTTPStatusError):
        greenhouse.fetch_jobs("acme", client)


def test_malformed_job_is_skipped_not_fatal(fake_client):
    broken = raw_job(id=102)
    del broken["title"]
    client = fake_client({PATH: (200, {"jobs": [raw_job(), broken]})})
    jobs = greenhouse.fetch_jobs("acme", client)
    assert [job.source_id for job in jobs] == ["101"]
