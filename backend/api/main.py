"""FastAPI app: create it, connect the database pool, register routes.

Run locally with:  uvicorn api.main:app --reload
Then open http://127.0.0.1:8000/docs for interactive API documentation.
"""

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pgvector.psycopg import register_vector
from psycopg_pool import ConnectionPool

from api.ratelimit import RateLimiter
from api.routes import router
from api.services import Services, gemini_services
from db.connection import get_database_url
from embeddings.gemini import QuotaExhaustedError
from llm.gemini_text import ModelOutputError

logger = logging.getLogger(__name__)


def make_pool(url: str) -> ConnectionPool:
    """A few connections kept open and reused, instead of connecting per request."""
    return ConnectionPool(
        url,
        min_size=1,
        max_size=5,
        configure=register_vector,  # every new connection understands vector columns
        check=ConnectionPool.check_connection,  # replace connections Neon closed while idle
        open=True,
    )


def create_app(
    pool: ConnectionPool | None = None,
    services: Services | None = None,
    llm_limiter: RateLimiter | None = None,
) -> FastAPI:
    """Build the app. Tests pass their own pool and fake services."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Runs once at startup (before the first request) and once at shutdown.
        owns_pool = pool is None
        app.state.pool = pool or make_pool(get_database_url())
        app.state.services = services or gemini_services()
        yield
        if owns_pool:
            app.state.pool.close()

    app = FastAPI(
        title="Career Agent Lite API",
        description="Preference memory, job matching with reasons, grounded resume tailoring.",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.llm_limiter = llm_limiter or RateLimiter(max_calls=10, per_seconds=60)

    raw_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173")
    origins = [o.strip() for o in raw_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in origins if o.strip()],
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(QuotaExhaustedError)
    async def quota_used_up(request: Request, error: QuotaExhaustedError):
        return JSONResponse(
            status_code=503,
            content={"detail": "The AI service is busy or out of quota. Please try again later."},
        )

    # Only errors from the model's answer become 502. Our own validation bugs must not be
    # disguised as "the AI returned an invalid answer".
    @app.exception_handler(ModelOutputError)
    async def bad_model_output(request: Request, error: ModelOutputError):
        logger.warning("Model returned invalid output: %s", error)
        return JSONResponse(
            status_code=502,
            content={"detail": "The AI returned an invalid answer. Please try again."},
        )

    app.include_router(router)
    return app


app = create_app()
