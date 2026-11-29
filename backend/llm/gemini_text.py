"""Ask a Gemini text model for JSON that matches a pydantic model."""

import os
import time
from collections.abc import Callable

from google import genai
from google.genai import types
from pydantic import BaseModel

from embeddings.gemini import call_with_retries


def get_text_model() -> str:
    model = os.getenv("GEMINI_TEXT_MODEL")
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
        return schema.model_validate_json(response.text)

    return call_with_retries(call, sleep)
