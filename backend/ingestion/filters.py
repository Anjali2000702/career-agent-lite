"""Decide which jobs are tech roles worth keeping."""

import re

# A title must match one of these to count as a tech role...
_TECH = re.compile(
    r"engineer|developer|software|programmer|machine learning|\bml\b|\bai\b|"
    r"data scien|data analy|applied scientist|research scientist|\bsre\b|devops|"
    r"backend|back-end|frontend|front-end|full.?stack|\bllm\b|\bnlp\b",
    re.IGNORECASE,
)

# ...and must not match any of these (customer-facing or non-engineering roles
# whose titles still contain words like "engineer" or "AI").
_NOT_TECH = re.compile(
    r"\bsales\b|account executive|account manager|marketing|recruit|"
    r"counsel|legal|finance|accountant|customer success|partner manager|collection",
    re.IGNORECASE,
)


def is_tech_role(title: str) -> bool:
    """True if a job title looks like an engineering, data or ML role."""
    return bool(_TECH.search(title)) and not _NOT_TECH.search(title)
