"""Ask a Gemini text model for JSON that matches a pydantic model."""

import os
import time
from collections.abc import Callable

from google import genai
from google.genai import types
from pydantic import BaseModel, ValidationError

from embeddings.gemini import MAX_ATTEMPTS, call_with_retries


class ModelOutputError(RuntimeError):
    """Gemini answered, but not with valid JSON in the requested shape (or with nothing)."""


def get_text_model() -> str:
    model = (os.getenv("GEMINI_TEXT_MODEL") or "").strip()
    if not model:
        raise RuntimeError(
            "GEMINI_TEXT_MODEL is not set. Add a model from `python -m llm.list_models` to .env."
        )
    return model


def generate_structured[M: BaseModel](
    client: genai.Client,
    system: str,
    prompt: str,
    schema: type[M],
    temperature: float = 0.2,
    sleep: Callable[[float], None] = time.sleep,
    attempts: int = MAX_ATTEMPTS,
    max_wait: float = 60,
) -> M:
    """Send a prompt and get back an instance of `schema`, validated by pydantic.

    response_schema makes Gemini produce JSON in exactly that shape (structured
    output). We still validate it ourselves: never trust model output blindly.
    """
    config = types.GenerateContentConfig(
        system_instruction=system,
        response_mime_type="application/json",
        response_schema=schema,
        temperature=temperature,
    )

    def call() -> M:
        response = client.models.generate_content(
            model=get_text_model(), contents=prompt, config=config
        )
        if not response.text:  # e.g. the response was blocked or empty
            raise ModelOutputError("Gemini returned an empty answer")
        try:
            return schema.model_validate_json(response.text)
        except ValidationError as error:
            raise ModelOutputError(f"Gemini's answer didn't match {schema.__name__}") from error

    return call_with_retries(call, sleep, attempts, max_wait)
