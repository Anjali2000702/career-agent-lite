"""Create or update the database tables from schema.sql.

Run with:  python -m db.init_db
"""

from pathlib import Path

from db.connection import get_connection

SCHEMA_FILE = Path(__file__).parent / "schema.sql"


def init_db(connection) -> None:
    """Run every statement in schema.sql. Safe to repeat."""
    connection.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
    connection.commit()


def main() -> None:
    with get_connection(register_vectors=False) as connection:
        init_db(connection)
        columns = connection.execute(
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE table_name = 'jobs' ORDER BY ordinal_position"
        ).fetchall()
    print(f"Table 'jobs' is ready with {len(columns)} columns:")
    for name, data_type in columns:
        print(f"  {name:15} {data_type}")


if __name__ == "__main__":
    main()
