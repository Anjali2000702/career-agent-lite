"""API tests. Gemini is always fake. Database tests run where TEST_DATABASE_URL is set."""

import os
import re

import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from api.ratelimit import RateLimiter
from api.services import Services
from embeddings.gemini import QuotaExhaustedError
from matching.judge import JobJudgement, Judgements
from memory.models import Dealbreaker, Preferences
from tailoring.tailor import BulletEdit, TailoredDraft

TEST_DB_URL = os.getenv("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL not set")

RESUME = """## Skills
- Languages: Python, SQL
## Project: Repo Analyzer | FastAPI
- Built a RAG assistant over GitHub repositories for semantic search.
"""


def unit(i: int) -> list[float]:
    v = [0.0] * 768
    v[i] = 1.0
    return v


class FakeGemini:
    """Answers by output type, like the real structured-output calls."""

    def __init__(self):
        self.calls = []
        self.fail_with_quota = False

    def embed_query(self, text):
        self.calls.append("embed")
        return unit(1)

    def generate(self, system, prompt, schema, temperature):
        self.calls.append(schema.__name__)
        if self.fail_with_quota:
            raise QuotaExhaustedError("daily quota")
        if schema is Preferences:
            return Preferences(
                target_roles=["ML engineer"],
                interests=["agents"],
                dealbreakers=[Dealbreaker(kind="keyword", value="crypto", reason="no crypto")],
                summary="ML roles on agents, no crypto.",
            )
        if schema is Judgements:
            ids = re.findall(r"\[(J\d+)\]", prompt)
            return Judgements(
                judgements=[
                    JobJudgement(job_id=i, label="strong fit", reason="Agents.", to_check="Years.")
                    for i in ids
                ]
            )
        if schema is TailoredDraft:
            return TailoredDraft(
                headline="Python engineer building RAG systems.",
                skills=["Python", "Kubernetes"],
                edits=[BulletEdit(bullet_id="B1", rewritten="Built a RAG assistant with PyTorch.")],
            )
        raise AssertionError(schema)


def test_health_needs_no_database():
    with TestClient(create_app(pool=object(), services=Services(None, None))) as client:
        assert client.get("/health").json() == {"status": "ok"}


def test_rate_limiter_blocks_after_limit_then_recovers():
    now = [0.0]
    limiter = RateLimiter(max_calls=2, per_seconds=60, clock=lambda: now[0])
    limiter.check("ip")
    limiter.check("ip")
    with pytest.raises(Exception) as error:
        limiter.check("ip")
    assert error.value.status_code == 429
    limiter.check("other-ip")  # limits are per client
    now[0] = 61
    limiter.check("ip")  # a minute later it works again


def test_invalid_user_id_is_rejected():
    with TestClient(create_app(pool=object(), services=Services(None, None))) as client:
        assert client.get("/users/Bad%20Name!/preferences").status_code == 422


@pytest.fixture
def api():
    """An app wired to the throwaway test database and a fake Gemini."""
    import psycopg
    from psycopg_pool import ConnectionPool

    from db.init_db import init_db
    from db.jobs_repo import save_embeddings, upsert_jobs
    from ingestion.models import Job

    assert "neon.tech" not in TEST_DB_URL
    with psycopg.connect(TEST_DB_URL) as connection:
        connection.execute("DROP TABLE IF EXISTS jobs, users, recommendation_cache")
        init_db(connection)
        from pgvector.psycopg import register_vector

        register_vector(connection)
        jobs = [
            Job(source="greenhouse", source_id="1", company="Acme", title="ML Engineer",
                url="https://acme.example/1", description="Build LLM agents. " * 50),
            Job(source="greenhouse", source_id="2", company="Coinco", title="ML Engineer",
                url="https://coin.example/2", description="Crypto agents. " * 50),
        ]  # fmt: skip
        from datetime import UTC, datetime

        upsert_jobs(connection, jobs, datetime.now(UTC))
        save_embeddings(connection, [("greenhouse:1", unit(1)), ("greenhouse:2", unit(2))])
        connection.commit()

    from pgvector.psycopg import register_vector

    pool = ConnectionPool(TEST_DB_URL, min_size=1, max_size=2, configure=register_vector, open=True)
    fake = FakeGemini()
    app = create_app(pool=pool, services=Services(fake.embed_query, fake.generate),
                     llm_limiter=RateLimiter(100, 60))  # fmt: skip
    with TestClient(app) as client:
        yield client, fake
    pool.close()


@needs_db
def test_chat_saves_preferences_and_reports_changes(api):
    client, _ = api
    response = client.post("/users/anjali/chat", json={"message": "ML roles, no crypto"})
    assert response.status_code == 200
    assert "+ target_roles: ML engineer" in response.json()["changes"]
    saved = client.get("/users/anjali/preferences").json()
    assert saved["preferences"]["summary"] == "ML roles on agents, no crypto."
    assert saved["has_resume"] is False


@needs_db
def test_recommendations_apply_rules_judge_and_cache(api):
    client, fake = api
    client.post("/users/anjali/chat", json={"message": "ML roles, no crypto"})

    first = client.get("/users/anjali/recommendations").json()
    assert [p["job"]["uid"] for p in first["picks"]] == ["greenhouse:1"]  # crypto job set aside
    assert first["picks"][0]["label"] == "strong fit"
    assert {"reason": "mentions crypto (no crypto)", "count": 1} in first["set_aside"]
    assert first["cached"] is False

    calls_before = len(fake.calls)
    second = client.get("/users/anjali/recommendations").json()
    assert second["cached"] is True
    assert len(fake.calls) == calls_before  # served from cache: no Gemini calls


@needs_db
def test_recommendations_before_chat_is_404(api):
    client, _ = api
    assert client.get("/users/newuser/recommendations").status_code == 404


@needs_db
def test_resume_then_tailor_rejects_invented_claims(api):
    client, _ = api
    assert (
        client.put("/users/anjali/resume", json={"markdown": "no bullets here at all"}).status_code
        == 422
    )
    assert client.put("/users/anjali/resume", json={"markdown": RESUME}).json() == {
        "skills": 2,
        "bullets": 1,
    }

    result = client.post("/users/anjali/tailor", json={"job_uid": "greenhouse:1"}).json()
    assert result["skills"] == ["Python"]
    assert result["rejected_skills"] == ["Kubernetes"]
    assert result["edits"][0]["accepted"] is False  # PyTorch isn't in the resume
    assert "PyTorch" in result["edits"][0]["problems"][0]


@needs_db
def test_tailor_errors(api):
    client, _ = api
    assert client.post("/users/nobody/tailor", json={"job_uid": "greenhouse:1"}).status_code == 400
    client.put("/users/anjali/resume", json={"markdown": RESUME})
    assert client.post("/users/anjali/tailor", json={"job_uid": "nope:1"}).status_code == 404


@needs_db
def test_quota_error_becomes_503(api):
    client, fake = api
    fake.fail_with_quota = True
    response = client.post("/users/anjali/chat", json={"message": "hi"})
    assert response.status_code == 503
    assert "quota" in response.json()["detail"]


@needs_db
def test_get_job(api):
    client, _ = api
    assert client.get("/jobs/greenhouse:1").json()["title"] == "ML Engineer"
    assert client.get("/jobs/nope:9").status_code == 404


def test_root_redirects_to_docs():
    app = create_app(pool=object(), services=Services(None, None))
    with TestClient(app) as client:
        response = client.get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/docs"


@needs_db
def test_document_download_rechecks_what_the_browser_sends(api):
    import io

    from pypdf import PdfReader

    client, _ = api
    client.put("/users/anjali/resume", json={"markdown": "# Anjali\n" + RESUME})
    tampered = {
        "job_uid": "greenhouse:1",
        "format": "pdf",
        "headline": "Python engineer.",
        "skills": ["Python", "Kubernetes"],  # Kubernetes is not in the resume
        "edits": [{"bullet_id": "B1", "rewritten": "Built a RAG assistant with PyTorch on AWS."}],
    }
    response = client.post("/users/anjali/tailor/document", json=tampered)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert 'filename="resume_Acme.pdf"' in response.headers["content-disposition"]
    text = PdfReader(io.BytesIO(response.content)).pages[0].extract_text()
    assert "Anjali" in text
    assert "Kubernetes" not in text and "PyTorch" not in text  # re-checked and dropped

    word = client.post("/users/anjali/tailor/document", json={**tampered, "format": "docx"})
    assert word.status_code == 200 and word.content[:2] == b"PK"  # .docx is a zip file


@needs_db
def test_document_requires_resume_and_known_job(api):
    client, _ = api
    body = {"job_uid": "greenhouse:1", "format": "pdf"}
    assert client.post("/users/nobody/tailor/document", json=body).status_code == 400
    client.put("/users/anjali/resume", json={"markdown": RESUME})
    assert (
        client.post("/users/anjali/tailor/document", json={**body, "job_uid": "x:1"}).status_code
        == 404
    )
    assert (
        client.post("/users/anjali/tailor/document", json={**body, "format": "txt"}).status_code
        == 422
    )


def test_rate_limit_key_ignores_ips_the_client_made_up():
    from starlette.requests import Request

    from api.ratelimit import client_key

    def request_with(header):
        scope = {"type": "http", "headers": [(b"x-forwarded-for", header.encode())],
                 "client": ("10.0.0.1", 1234)}  # fmt: skip
        return Request(scope)

    # The client sent "6.6.6.6"; Render's proxy appended the real address last.
    assert client_key(request_with("6.6.6.6, 203.0.113.7")) == "203.0.113.7"
    assert client_key(request_with("203.0.113.7")) == "203.0.113.7"


def test_rate_limiter_forgets_quiet_clients():
    now = [0.0]
    limiter = RateLimiter(max_calls=5, per_seconds=60, clock=lambda: now[0], max_clients=2)
    limiter.check("a")
    limiter.check("b")
    now[0] = 120  # a minute later both are quiet; the table is full, so a sweep runs
    limiter.check("c")
    assert set(limiter.calls) == {"c"}


@needs_db
def test_model_output_error_becomes_502(api):
    from llm.gemini_text import ModelOutputError

    client, fake = api

    def broken(system, prompt, schema, temperature):
        raise ModelOutputError("bad json")

    client.app.state.services.generate = broken
    response = client.post("/users/anjali/chat", json={"message": "hi"})
    assert response.status_code == 502
    assert "invalid answer" in response.json()["detail"]


@needs_db
def test_old_cache_format_is_treated_as_a_miss(api):
    import psycopg
    from psycopg.types.json import Jsonb

    from db.cache_repo import prefs_hash
    from db.users_repo import load_preferences

    client, _ = api
    client.post("/users/anjali/chat", json={"message": "ML roles, no crypto"})
    with psycopg.connect(TEST_DB_URL) as connection:
        prefs = load_preferences(connection, "anjali")
        connection.execute(
            "INSERT INTO recommendation_cache (user_id, prefs_hash, payload) VALUES (%s, %s, %s)",
            ("anjali", prefs_hash(prefs), Jsonb({"old": "shape"})),
        )
    response = client.get("/users/anjali/recommendations")
    assert response.status_code == 200 and response.json()["cached"] is False


@needs_db
def test_document_rejects_oversized_input(api):
    client, _ = api
    body = {"job_uid": "greenhouse:1", "format": "pdf",
            "edits": [{"bullet_id": "B1", "rewritten": "x" * 5000}]}  # fmt: skip
    assert client.post("/users/anjali/tailor/document", json=body).status_code == 422
