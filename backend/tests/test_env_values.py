"""Secrets pasted into GitHub/Render often end with a hidden newline; we must ignore it."""

from db.connection import get_database_url


def test_database_url_strips_trailing_newline(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h/db?channel_binding=require\n")
    assert get_database_url().endswith("channel_binding=require")
