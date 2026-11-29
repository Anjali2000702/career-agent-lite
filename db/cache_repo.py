"""Saved recommendations, so reloading the page doesn't spend Gemini quota."""

import hashlib
from datetime import timedelta

import psycopg
from psycopg.types.json import Jsonb

from memory.models import Preferences

CACHE_HOURS = 12  # jobs refresh nightly, so half a day is fresh enough


def prefs_hash(prefs: Preferences) -> str:
    return hashlib.sha256(prefs.model_dump_json().encode()).hexdigest()


def load_cached(connection: psycopg.Connection, user_id: str, prefs: Preferences) -> dict | None:
    """Cached payload, if preferences are unchanged and it's recent enough."""
    row = connection.execute(
        "SELECT payload FROM recommendation_cache "
        "WHERE user_id = %s AND prefs_hash = %s AND created_at > now() - %s",
        (user_id, prefs_hash(prefs), timedelta(hours=CACHE_HOURS)),
    ).fetchone()
    return row[0] if row else None


def save_cached(
    connection: psycopg.Connection, user_id: str, prefs: Preferences, payload: dict
) -> None:
    connection.execute(
        "INSERT INTO recommendation_cache (user_id, prefs_hash, payload) VALUES (%s, %s, %s) "
        "ON CONFLICT (user_id) DO UPDATE SET prefs_hash = EXCLUDED.prefs_hash, "
        "payload = EXCLUDED.payload, created_at = now()",
        (user_id, prefs_hash(prefs), Jsonb(payload)),
    )
