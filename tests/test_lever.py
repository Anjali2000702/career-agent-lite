from datetime import UTC, datetime

from ingestion import lever

PATH = "/v0/postings/acme"


def raw_job(**overrides):
    job = {
        "id": "abc-123",
        "text": "ML Engineer",
        "hostedUrl": "https://jobs.lever.co/acme/abc-123",
        "createdAt": 1_767_225_600_000,  # 1 Jan 2026 00:00 UTC, in milliseconds
        "workplaceType": "hybrid",
        "categories": {
            "allLocations": ["Bengaluru", "Pune"],
            "department": "Engineering",
            "team": "Search",
        },
        "descriptionPlain": "Intro text.",
        "lists": [{"text": "What you will do:", "content": "<li>Train models</li>"}],
        "additionalPlain": "Closing text.",
    }
    job.update(overrides)
    return job


def test_converts_lever_job(fake_client):
    client = fake_client({PATH: (200, [raw_job()])})
    [job] = lever.fetch_jobs("acme", client, company="Acme Corp")

    assert job.uid == "lever:abc-123"
    assert job.company == "Acme Corp"
    assert job.location == "Bengaluru, Pune"
    assert job.workplace_type == "hybrid"
    assert job.departments == ["Engineering", "Search"]
    assert job.posted_at == datetime(2026, 1, 1, tzinfo=UTC)
    assert job.updated_at is None


def test_description_joins_all_parts_in_order(fake_client):
    client = fake_client({PATH: (200, [raw_job()])})
    [job] = lever.fetch_jobs("acme", client)
    assert job.description == "Intro text.\n\nWhat you will do:\nTrain models\n\nClosing text."


def test_company_defaults_to_board_name(fake_client):
    client = fake_client({PATH: (200, [raw_job()])})
    [job] = lever.fetch_jobs("acme", client)
    assert job.company == "Acme"


def test_missing_board_returns_empty_list(fake_client):
    assert lever.fetch_jobs("acme", fake_client({})) == []
