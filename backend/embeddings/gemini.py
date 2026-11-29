"""Call Gemini's embedding model safely: batching, pacing, retries, normalization."""

import logging
import math
import os
import time
from collections import deque
from collections.abc import Callable

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

load_dotenv()
logger = logging.getLogger(__name__)

MODEL = "gemini-embedding-001"
DIMENSIONS = 768  # must match vector(768) in db/schema.sql
RETRYABLE_CODES = {429, 500, 502, 503, 504}  # rate limited or temporary server error
MAX_ATTEMPTS = 6


class QuotaExhaustedError(RuntimeError):
    """Raised when Gemini keeps refusing requests, e.g. the daily quota is used up."""


def get_client() -> genai.Client:
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key or api_key == "your-gemini-api-key-here":
        raise RuntimeError("GEMINI_API_KEY is not set. Add your key to the .env file.")
    return genai.Client(api_key=api_key)


def normalize(values: list[float]) -> list[float]:
    """Scale a vector to length 1.

    Gemini only normalizes full 3072-number embeddings. Shortened ones (our 768)
    must be normalized by us, so that cosine distance compares direction only.
    """
    length = math.sqrt(sum(v * v for v in values))
    return [v / length for v in values] if length else values


def estimate_tokens(text: str) -> int:
    """Rough rule for English: about 4 characters per token."""
    return max(1, len(text) // 4)


class TokenBudget:
    """Keeps us under a tokens-per-minute limit by waiting when needed."""

    def __init__(
        self,
        tokens_per_minute: int,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.limit = tokens_per_minute
        self.clock = clock
        self.sleep = sleep
        self.sent: deque[tuple[float, int]] = deque()  # (time, tokens) in the last minute

    def wait_for(self, tokens: int) -> None:
        while True:
            now = self.clock()
            while self.sent and now - self.sent[0][0] >= 60:
                self.sent.popleft()  # forget anything older than a minute
            used = sum(count for _, count in self.sent)
            if used + tokens <= self.limit or not self.sent:
                self.sent.append((now, tokens))
                return
            wait = 60 - (now - self.sent[0][0]) + 0.1
            logger.info("Pacing: waiting %.0fs to stay under %d tokens/min", wait, self.limit)
            self.sleep(wait)


def is_daily_quota_error(error: errors.APIError) -> bool:
    """Google names the exceeded quota in the error, e.g. "...RequestsPerDayPerProject..."."""
    return error.code == 429 and "PerDay" in str(error.details)


def call_with_retries[T](
    call: Callable[[], T],
    sleep: Callable[[float], None] = time.sleep,
    attempts: int = MAX_ATTEMPTS,
    max_wait: float = 60,
) -> T:
    """Run a Gemini API call, retrying temporary failures. Shared by all our Gemini calls.

    Batch jobs (nightly refresh) use the defaults: up to 6 tries, waiting up to a minute.
    Web requests pass attempts=2, max_wait=5: a user shouldn't stare at a spinner for
    minutes; better to fail fast with a clear "try again" message.
    """
    for attempt in range(1, attempts + 1):
        try:
            return call()
        except errors.APIError as error:
            if error.code not in RETRYABLE_CODES:
                raise  # e.g. 400 bad request or 401/403 bad key: retrying won't help
            if is_daily_quota_error(error):
                # Daily limits only reset at midnight Pacific time; retrying is pointless.
                raise QuotaExhaustedError("Gemini daily quota used up") from error
            if attempt == attempts:
                raise QuotaExhaustedError(
                    f"Gemini still refusing after {attempts} attempts ({error.code})"
                ) from error
            # Rate limits reset per minute, so wait a minute for 429 (if allowed).
            wait = min(max_wait, 60 if error.code == 429 else 5 * 2**attempt)
            logger.warning("Gemini error %s, retry %d in %ds", error.code, attempt, wait)
            sleep(wait)
    raise AssertionError("unreachable")


def embed_texts(
    client: genai.Client,
    texts: list[str],
    task_type: str,
    sleep: Callable[[float], None] = time.sleep,
    attempts: int = MAX_ATTEMPTS,
    max_wait: float = 60,
) -> list[list[float]]:
    """Embed a batch of texts. Retries temporary errors, then gives up loudly.

    task_type: "RETRIEVAL_DOCUMENT" for jobs (things being searched),
               "RETRIEVAL_QUERY" for what a user is looking for.
    """
    config = types.EmbedContentConfig(task_type=task_type, output_dimensionality=DIMENSIONS)

    def call() -> list[list[float]]:
        response = client.models.embed_content(model=MODEL, contents=texts, config=config)
        return [normalize(list(e.values)) for e in response.embeddings]

    return call_with_retries(call, sleep, attempts, max_wait)
