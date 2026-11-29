"""One-time check: can we reach Neon, and is pgvector available?

Run with:  python -m db.check_connection
"""

from db.connection import get_connection


def main() -> None:
    # register_vectors=False: the extension may not exist yet on the first run.
    with get_connection(register_vectors=False) as connection:
        server_version = connection.execute("SHOW server_version").fetchone()[0]
        print(f"Connected to PostgreSQL {server_version}")

        connection.execute("CREATE EXTENSION IF NOT EXISTS vector")
        connection.commit()

        vector_version = connection.execute(
            "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
        ).fetchone()[0]
        print(f"pgvector extension is enabled (version {vector_version})")

        # Quick sanity test: distance between two tiny vectors.
        distance = connection.execute(
            "SELECT '[1, 0, 0]'::vector <=> '[0, 1, 0]'::vector"
        ).fetchone()[0]
        print(f"Cosine distance test: {distance} (expected 1.0)")


if __name__ == "__main__":
    main()
