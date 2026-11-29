"""Load and save each user's preferences."""

import psycopg
from psycopg.types.json import Jsonb

from memory.models import Preferences


def load_preferences(connection: psycopg.Connection, user_id: str) -> Preferences:
    """A user's saved preferences, or empty ones for a new user."""
    row = connection.execute(
        "SELECT preferences FROM users WHERE user_id = %s", (user_id,)
    ).fetchone()
    return Preferences.model_validate(row[0]) if row else Preferences()


def save_preferences(connection: psycopg.Connection, user_id: str, prefs: Preferences) -> None:
    connection.execute(
        "INSERT INTO users (user_id, preferences) VALUES (%s, %s) "
        "ON CONFLICT (user_id) DO UPDATE SET preferences = EXCLUDED.preferences, "
        "updated_at = now()",
        (user_id, Jsonb(prefs.model_dump())),
    )


def load_resume(connection: psycopg.Connection, user_id: str) -> str | None:
    row = connection.execute(
        "SELECT resume_md FROM users WHERE user_id = %s", (user_id,)
    ).fetchone()
    return row[0] if row else None


def save_resume(connection: psycopg.Connection, user_id: str, markdown: str) -> None:
    connection.execute(
        "INSERT INTO users (user_id, resume_md) VALUES (%s, %s) "
        "ON CONFLICT (user_id) DO UPDATE SET resume_md = EXCLUDED.resume_md, updated_at = now()",
        (user_id, markdown),
    )
