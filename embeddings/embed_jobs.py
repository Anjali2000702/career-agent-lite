"""Embed every active job that doesn't have an embedding yet.

Run with:  python -m embeddings.embed_jobs
           python -m embeddings.embed_jobs --limit 40   (try a small batch first)

Safe to stop and re-run: each batch is saved as soon as it's done, and the next
run only picks up jobs that are still missing an embedding.
"""

import argparse
import logging
import time
from collections.abc import Callable

import psycopg

from db.connection import get_connection
from db.jobs_repo import count_jobs, fetch_jobs_to_embed, save_embeddings
from embeddings.gemini import (
    QuotaExhaustedError,
    TokenBudget,
    embed_texts,
    estimate_tokens,
    get_client,
)
from embeddings.job_text import build_job_text

logger = logging.getLogger(__name__)

BATCH_SIZE = 20  # texts per API request
DEFAULT_TOKENS_PER_MINUTE = 25_000  # stay a little under the free tier's limit


def embed_pending_jobs(
    connection: psycopg.Connection,
    embed: Callable[[list[str]], list[list[float]]],
    budget: TokenBudget,
    limit: int | None = None,
) -> int:
    """Embed jobs batch by batch until none are left (or `limit` is reached).

    Returns how many jobs were embedded. Stops early, keeping saved progress,
    if Gemini's quota is used up.
    """
    done = 0
    start = time.perf_counter()
    while limit is None or done < limit:
        size = BATCH_SIZE if limit is None else min(BATCH_SIZE, limit - done)
        rows = fetch_jobs_to_embed(connection, size)
        # End the read transaction now. The pacing wait and the API call below can
        # take minutes, and an open-but-idle transaction gets killed by Neon.
        connection.commit()
        if not rows:
            break  # everything is embedded

        texts = [build_job_text(**row.text_fields) for row in rows]
        budget.wait_for(sum(estimate_tokens(text) for text in texts))
        try:
            vectors = embed(texts)
        except QuotaExhaustedError as error:
            logger.error("%s. Progress is saved; run again later to continue.", error)
            break

        # strict=True: if Gemini returned a different number of vectors, fail
        # instead of silently saving vectors against the wrong jobs.
        pairs = [(row.uid, vec) for row, vec in zip(rows, vectors, strict=True)]
        save_embeddings(connection, pairs)
        connection.commit()  # save each batch immediately
        done += len(rows)
        logger.info("Embedded %d jobs (%.0fs)", done, time.perf_counter() - start)
    return done


def main() -> None:
    parser = argparse.ArgumentParser(description="Embed jobs that have no embedding yet.")
    parser.add_argument("--limit", type=int, default=None, help="stop after this many jobs")
    parser.add_argument("--tpm", type=int, default=DEFAULT_TOKENS_PER_MINUTE, help="tokens/min")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("google_genai").setLevel(logging.WARNING)

    client = get_client()

    def embed(texts: list[str]) -> list[list[float]]:
        return embed_texts(client, texts, task_type="RETRIEVAL_DOCUMENT")

    with get_connection() as connection:
        done = embed_pending_jobs(connection, embed, TokenBudget(args.tpm), args.limit)
        counts = count_jobs(connection)

    print(f"\nEmbedded {done} jobs this run")
    print(f"Database: {counts['embedded']} of {counts['active']} active jobs embedded")


if __name__ == "__main__":
    main()
