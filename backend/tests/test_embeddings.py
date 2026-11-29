import math
from types import SimpleNamespace

import pytest
from google.genai import errors

from embeddings.gemini import (
    QuotaExhaustedError,
    TokenBudget,
    embed_texts,
    estimate_tokens,
    normalize,
)
from embeddings.job_text import MAX_DESCRIPTION_CHARS, build_job_text


class FakeGeminiClient:
    """Stands in for genai.Client. Fails `failures` times with `code`, then succeeds."""

    def __init__(self, failures=0, code=429):
        self.failures = failures
        self.code = code
        self.calls = 0
        self.models = self  # the real client is called as client.models.embed_content

    def embed_content(self, model, contents, config):
        self.calls += 1
        if self.calls <= self.failures:
            raise errors.APIError(self.code, {"error": {"message": "fake error"}})
        embeddings = [SimpleNamespace(values=[3.0, 4.0]) for _ in contents]
        return SimpleNamespace(embeddings=embeddings)


def no_sleep(seconds):
    pass


def test_normalize_gives_length_one():
    vector = normalize([3.0, 4.0])
    assert vector == [0.6, 0.8]
    assert math.isclose(math.sqrt(sum(v * v for v in vector)), 1.0)


def test_normalize_leaves_zero_vector_alone():
    assert normalize([0.0, 0.0]) == [0.0, 0.0]


def test_estimate_tokens_is_about_four_chars_each():
    assert estimate_tokens("a" * 400) == 100
    assert estimate_tokens("") == 1


def test_embed_texts_returns_one_normalized_vector_per_text():
    client = FakeGeminiClient()
    vectors = embed_texts(client, ["a", "b"], task_type="RETRIEVAL_DOCUMENT", sleep=no_sleep)
    assert vectors == [[0.6, 0.8], [0.6, 0.8]]


def test_embed_texts_retries_rate_limits_then_succeeds():
    client = FakeGeminiClient(failures=2, code=429)
    waits = []
    vectors = embed_texts(client, ["a"], task_type="RETRIEVAL_DOCUMENT", sleep=waits.append)
    assert vectors == [[0.6, 0.8]]
    assert client.calls == 3
    assert waits == [60, 60]  # rate limits reset per minute


def test_embed_texts_gives_up_after_max_attempts():
    client = FakeGeminiClient(failures=100, code=429)
    with pytest.raises(QuotaExhaustedError):
        embed_texts(client, ["a"], task_type="RETRIEVAL_DOCUMENT", sleep=no_sleep)


def test_embed_texts_does_not_retry_bad_requests():
    client = FakeGeminiClient(failures=1, code=400)
    with pytest.raises(errors.APIError):
        embed_texts(client, ["a"], task_type="RETRIEVAL_DOCUMENT", sleep=no_sleep)
    assert client.calls == 1


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def test_token_budget_waits_only_when_over_the_limit():
    clock = FakeClock()
    budget = TokenBudget(tokens_per_minute=1000, clock=clock, sleep=clock.sleep)
    budget.wait_for(600)
    budget.wait_for(400)  # exactly at the limit: no wait
    assert clock.now == 0
    budget.wait_for(100)  # over the limit: must wait for the first minute to pass
    assert clock.now >= 60


def test_job_text_puts_key_facts_first():
    text = build_job_text(
        title="ML Engineer",
        company="Acme",
        location="Bengaluru",
        workplace_type="hybrid",
        departments=["AI", "Search"],
        description="Train ranking models.",
    )
    assert text.splitlines()[:5] == [
        "Job title: ML Engineer",
        "Company: Acme",
        "Location: Bengaluru",
        "Workplace: hybrid",
        "Team: AI, Search",
    ]
    assert text.endswith("Train ranking models.")


def test_job_text_trims_long_descriptions_at_a_word_boundary():
    description = "word " * 1000
    text = build_job_text("T", "C", None, None, [], description)
    body = text.split("\n\n", 1)[1]
    assert len(body) <= MAX_DESCRIPTION_CHARS
    assert body.endswith("word")


def test_daily_quota_stops_immediately_without_retrying():
    client = FakeGeminiClient()

    def daily_limit(model, contents, config):
        client.calls += 1
        details = {
            "error": {
                "code": 429,
                "message": "Quota exceeded",
                "details": [{"violations": [{"quotaId": "EmbedRequestsPerDayPerProject"}]}],
            }
        }
        raise errors.APIError(429, details)

    client.embed_content = daily_limit
    waits = []
    with pytest.raises(QuotaExhaustedError):
        embed_texts(client, ["a"], task_type="RETRIEVAL_DOCUMENT", sleep=waits.append)
    assert client.calls == 1 and waits == []  # no pointless 5-minute retry loop


def test_structured_generation_validates_model_output(monkeypatch):
    """generate_structured returns a validated pydantic object from the JSON reply."""
    from llm.gemini_text import generate_structured
    from memory.models import Preferences

    monkeypatch.setenv("GEMINI_TEXT_MODEL", "fake-model")
    reply = '{"locations": ["Pune"], "workplace_types": ["remote"], "summary": "Pune."}'

    class FakeModels:
        def generate_content(self, model, contents, config):
            assert model == "fake-model"
            assert config.response_mime_type == "application/json"
            return SimpleNamespace(text=reply)

    client = SimpleNamespace(models=FakeModels())
    prefs = generate_structured(client, "system", "prompt", Preferences, sleep=no_sleep)
    assert prefs.locations == ["Pune"] and prefs.workplace_types == ["remote"]


def test_structured_generation_rejects_invalid_values(monkeypatch):
    from llm.gemini_text import ModelOutputError, generate_structured
    from memory.models import Preferences

    monkeypatch.setenv("GEMINI_TEXT_MODEL", "fake-model")

    class FakeModels:
        def __init__(self, text):
            self.text = text

        def generate_content(self, model, contents, config):
            return SimpleNamespace(text=self.text)

    for bad in ['{"workplace_types": ["on the moon"]}', "", None]:  # wrong value, empty, blocked
        client = SimpleNamespace(models=FakeModels(bad))
        with pytest.raises(ModelOutputError):
            generate_structured(client, "s", "p", Preferences, sleep=no_sleep)


def test_web_requests_retry_once_with_a_short_wait():
    client = FakeGeminiClient(failures=100, code=429)
    waits = []
    with pytest.raises(QuotaExhaustedError):
        embed_texts(client, ["a"], "RETRIEVAL_QUERY", sleep=waits.append, attempts=2, max_wait=5)
    assert client.calls == 2 and waits == [5]  # not 5 x 60 seconds
