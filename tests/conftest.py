"""Shared test helpers. pytest loads this file automatically."""

import httpx
import pytest


def make_client(routes: dict[str, tuple[int, object]]) -> httpx.Client:
    """A fake HTTP client: answers from `routes` instead of the internet.

    routes maps a URL path (e.g. "/v1/boards/acme/jobs") to (status_code, json_body).
    Any path not listed returns 404, like a missing job board.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        status, body = routes.get(request.url.path, (404, {"error": "not found"}))
        return httpx.Response(status, json=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture
def fake_client():
    """Lets a test write `fake_client({...})` to get a client with its own routes."""
    clients: list[httpx.Client] = []

    def _make(routes: dict[str, tuple[int, object]]) -> httpx.Client:
        client = make_client(routes)
        clients.append(client)
        return client

    yield _make
    for client in clients:
        client.close()
