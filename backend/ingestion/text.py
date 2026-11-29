"""Helpers for turning job-board HTML into clean plain text."""

import html
import re

_TAG = re.compile(r"<[^>]+>")
_SPACES = re.compile(r"[ \t\r\f\v]+")
_BLANK_LINES = re.compile(r"\n\s*\n+")
_BLOCK_END = re.compile(r"</(p|div|li|h[1-6]|ul|ol|tr)>|<br\s*/?>", re.IGNORECASE)


def html_to_text(raw: str | None) -> str:
    """Decode escaped HTML, strip the tags, and tidy the whitespace."""
    if not raw:
        return ""
    text = html.unescape(raw)  # "&lt;p&gt;" -> "<p>"
    text = _BLOCK_END.sub("\n", text)  # keep paragraph breaks as newlines
    text = _TAG.sub(" ", text)  # remove every remaining tag
    text = html.unescape(text)  # decode entities inside the text, e.g. "&amp;"
    text = text.replace("\xa0", " ")  # non-breaking spaces -> normal spaces
    text = _SPACES.sub(" ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    text = _BLANK_LINES.sub("\n\n", text)
    return text.strip()
