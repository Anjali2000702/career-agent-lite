"""Open connections to our Postgres database (Neon)."""

import os

import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector

load_dotenv()  # reads .env locally; does nothing on Render, where env vars are set directly


def get_database_url() -> str:
    """Read the connection string from the environment, with a clear error if missing."""
    # .strip(): a pasted secret often carries a hidden newline at the end
    url = (os.getenv("DATABASE_URL") or "").strip()
    if not url or "user:password@host" in url:
        raise RuntimeError(
            "DATABASE_URL is not set. Copy your Neon connection string into the .env file."
        )
    return url


def get_connection(register_vectors: bool = True) -> psycopg.Connection:
    """Open a new connection. Use it in a `with` block so it always closes."""
    connection = psycopg.connect(get_database_url())
    if register_vectors:
        register_vector(connection)  # needs the vector extension to already exist
    return connection
