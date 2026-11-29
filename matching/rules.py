"""Hard rules from the user's preferences. Plain code, no AI: fast, free, explainable."""

import re

from cleaning.flags import GHOST_IF_FLAGS
from matching.models import Candidate
from memory.models import Preferences

# Different spellings of the same place. Keys and values are lowercase.
LOCATION_ALIASES = {
    "bengaluru": ["bengaluru", "bangalore"],
    "gurugram": ["gurugram", "gurgaon", "delhi-ncr", "delhi ncr", "ncr"],
    "delhi": ["delhi", "new delhi", "delhi-ncr", "delhi ncr", "ncr"],
    "noida": ["noida", "delhi-ncr", "delhi ncr", "ncr"],
    "mumbai": ["mumbai", "bombay"],
    "hyderabad": ["hyderabad"],
    "pune": ["pune"],
    "chennai": ["chennai", "madras"],
}

# Remote jobs only count if they're open to someone in India. Many "remote" roles are
# limited to one place, e.g. "Remote - United States" or "Remote - Toronto".
REMOTE_OPEN_TO_INDIA = re.compile(r"india|apac|asia|anywhere|worldwide|global", re.IGNORECASE)
# What's left of a location after removing these is a place name (a limit).
REMOTE_FILLER = re.compile(r"remote|work from home|wfh|[\s,;/()\-\u2013\u2014|]+", re.IGNORECASE)

TOO_SENIOR = re.compile(
    r"\bsenior\b|\bsr\.?\b|\bstaff\b|\bprincipal\b|\blead\b|\bmanager\b|"
    r"\bdirector\b|\bhead of\b|\barchitect\b|\bdistinguished\b|\bvp\b",
    re.IGNORECASE,
)


def place_names(place: str) -> list[str]:
    """All spellings for a place the user mentioned."""
    key = place.strip().lower()
    return LOCATION_ALIASES.get(key, [key])


def is_remote(candidate: Candidate) -> bool:
    return candidate.workplace_type == "remote" or "remote" in (candidate.location or "").lower()


def remote_open_to_india(candidate: Candidate) -> bool:
    """True for "Remote - India", "Remote, APAC" or plain "Remote".

    False when any other place is named ("Remote - Toronto", "New York, NY"),
    because that names where the remote worker must live.
    """
    location = candidate.location or ""
    if REMOTE_OPEN_TO_INDIA.search(location):
        return True
    return REMOTE_FILLER.sub("", location) == ""


def contains_word(text: str, phrase: str) -> bool:
    """Whole-word match, so "ai" doesn't match "maintain"."""
    return re.search(rf"\b{re.escape(phrase)}\b", text, re.IGNORECASE) is not None


def exclusion_reason(prefs: Preferences, job: Candidate) -> str | None:
    """Why this job must be set aside, or None if it passes every rule."""
    location = job.location or ""
    text = f"{job.title}\n{job.description}"

    if len(job.ghost_flags) >= GHOST_IF_FLAGS:
        return f"likely ghost listing ({', '.join(job.warnings)})"

    for breaker in prefs.dealbreakers:
        value = breaker.value
        if breaker.kind == "company" and job.company.lower() == value.lower():
            return f"company {job.company} ({breaker.reason})"
        if breaker.kind == "location" and any(
            contains_word(location, name) for name in place_names(value)
        ):
            return f"located in {value} ({breaker.reason})"
        if breaker.kind == "workplace_type" and job.workplace_type == value.lower():
            return f"{value} role ({breaker.reason})"
        if breaker.kind == "keyword" and contains_word(text, value):
            return f"mentions {value} ({breaker.reason})"
        if breaker.kind == "seniority" and contains_word(job.title, value):
            return f"{value} level ({breaker.reason})"

    if prefs.seniority and set(prefs.seniority) <= {"intern", "entry"}:
        if TOO_SENIOR.search(job.title):
            return "too senior for an intern or entry-level search"

    if prefs.locations:
        in_preferred_place = any(
            contains_word(location, name)
            for place in prefs.locations
            for name in place_names(place)
        )
        remote_ok = "remote" in prefs.workplace_types and is_remote(job)
        if remote_ok and not remote_open_to_india(job):
            return f"remote only within another country ({location})"
        if not in_preferred_place and not remote_ok:
            return f"location {location or 'unknown'} is not in your preferred places"

    # With locations, "remote" only *adds* remote jobs ("Remote or Bengaluru" means any
    # role in Bengaluru, or a remote role), so the workplace check applies only without
    # locations. To rule out on-site everywhere, the user states it as a dealbreaker.
    if not prefs.locations and prefs.workplace_types and job.workplace_type:
        if job.workplace_type not in prefs.workplace_types:
            return f"{job.workplace_type} role, you want {'/'.join(prefs.workplace_types)}"

    return None
