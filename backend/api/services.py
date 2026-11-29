"""The outside services the API needs (Gemini), behind a small interface.

Routes call `services.embed_query(...)` and `services.generate(...)` and never touch
the Gemini SDK directly. Tests pass fake services, so they never call Gemini.
"""

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel

from embeddings.gemini import embed_texts, get_client
from llm.gemini_text import generate_structured

# A web request gets one quick retry, then a clear error (never minutes of waiting).
WEB_ATTEMPTS = 2
WEB_MAX_WAIT = 5


@dataclass
class Services:
    embed_query: Callable[[str], list[float]]
    # (system prompt, user prompt, output schema, temperature) -> instance of the schema
    generate: Callable[[str, str, type[BaseModel], float], BaseModel]


def gemini_services() -> Services:
    client = get_client()

    def embed_query(text: str) -> list[float]:
        vectors = embed_texts(
            client, [text], "RETRIEVAL_QUERY", attempts=WEB_ATTEMPTS, max_wait=WEB_MAX_WAIT
        )
        return vectors[0]

    def generate(system: str, prompt: str, schema: type[BaseModel], temperature: float):
        return generate_structured(
            client, system, prompt, schema, temperature,
            attempts=WEB_ATTEMPTS, max_wait=WEB_MAX_WAIT,
        )  # fmt: skip

    return Services(embed_query=embed_query, generate=generate)
