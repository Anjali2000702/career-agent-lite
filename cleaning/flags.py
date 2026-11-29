"""Find duplicate postings and ghost-job signals. Plain rules, no AI.

Pure functions only (no database), so every rule is easy to test.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

# Chosen from our data: median job age 71 days, 75th percentile 171, 90th 432.
# 60 days flagged 54% of jobs (noise); 180 flags roughly the oldest quarter.
STALE_AFTER_DAYS = 180
MASS_POSTED_AT = 3  # this many identical postings at once looks like resume collecting
VAGUE_UNDER_CHARS = 600  # real roles describe the work
REPOSTED_WITHIN_DAYS = 120  # a closed role reappearing within this window
GHOST_IF_FLAGS = 2  # this many signals together -> set aside as a likely ghost


@dataclass
class JobFacts:
    """Just the fields the rules need."""

    uid: str
    company: str
    title: str
    location: str | None
    description: str
    posted_at: datetime | None
    first_seen_at: datetime
    last_seen_at: datetime
    is_active: bool


@dataclass
class JobFlags:
    duplicate_of: str | None = None
    duplicate_count: int = 1
    ghost_flags: list[str] = field(default_factory=list)


def _normalize(text: str | None) -> str:
    """Lowercase, punctuation to spaces, collapse spaces: "SWE  3 (Remote)" -> "swe 3 remote"."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split())


def role_key(job: JobFacts) -> tuple[str, str, str]:
    """Two postings with the same key are the same role in the same place."""
    return (_normalize(job.company), _normalize(job.title), _normalize(job.location))


def age_days(job: JobFacts, now: datetime) -> int:
    """How long the job has been open, from the board's date or when we first saw it."""
    start = job.posted_at or job.first_seen_at
    return max(0, (now - start).days)


def compute_flags(jobs: list[JobFacts], now: datetime) -> dict[str, JobFlags]:
    """Flags for every active job. Inactive jobs are used only to detect reposts."""
    active = [j for j in jobs if j.is_active]
    result = {job.uid: JobFlags() for job in active}

    # 1) Duplicates: group identical roles, keep the newest posting.
    groups: dict[tuple, list[JobFacts]] = defaultdict(list)
    for job in active:
        groups[role_key(job)].append(job)
    for group in groups.values():
        group.sort(key=lambda j: (j.posted_at or j.first_seen_at, j.uid), reverse=True)
        primary = group[0]
        for job in group:
            result[job.uid].duplicate_count = len(group)
            if job is not primary:
                result[job.uid].duplicate_of = primary.uid

    # 2) Reposts: a closed job with the same key that disappeared before this one appeared.
    closed_by_key: dict[tuple, list[JobFacts]] = defaultdict(list)
    for job in jobs:
        if not job.is_active:
            closed_by_key[role_key(job)].append(job)

    # 3) Ghost signals.
    for job in active:
        flags = result[job.uid].ghost_flags
        if age_days(job, now) > STALE_AFTER_DAYS:
            flags.append("stale")
        if result[job.uid].duplicate_count >= MASS_POSTED_AT:
            flags.append("mass_posted")
        if any(
            old.last_seen_at <= job.first_seen_at
            and (job.first_seen_at - old.last_seen_at).days <= REPOSTED_WITHIN_DAYS
            for old in closed_by_key.get(role_key(job), [])
        ):
            flags.append("reposted")
        if len(job.description.strip()) < VAGUE_UNDER_CHARS:
            flags.append("vague")
    return result


def describe_flag(flag: str, days_open: int | None = None) -> str:
    """Human wording for a flag, shown as a warning."""
    if flag == "stale":
        return (
            f"open {days_open} days, may no longer be hiring" if days_open else "open a long time"
        )
    return {
        "mass_posted": "posted several times at once, may be collecting resumes",
        "reposted": "closed and posted again under a new id",
        "vague": "very short description",
    }.get(flag, flag)
