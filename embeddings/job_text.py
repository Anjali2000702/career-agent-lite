"""Build the text that represents a job for embedding."""

MAX_DESCRIPTION_CHARS = 2000  # ~500 tokens: enough meaning, protects our token quota


def build_job_text(
    title: str,
    company: str,
    location: str | None,
    workplace_type: str | None,
    departments: list[str] | None,
    description: str,
) -> str:
    """Put the most important facts first, then a trimmed description."""
    lines = [f"Job title: {title}", f"Company: {company}"]
    if location:
        lines.append(f"Location: {location}")
    if workplace_type:
        lines.append(f"Workplace: {workplace_type}")
    if departments:
        lines.append(f"Team: {', '.join(departments)}")
    trimmed = description[:MAX_DESCRIPTION_CHARS]
    if len(description) > MAX_DESCRIPTION_CHARS:
        trimmed = trimmed.rsplit(" ", 1)[0]  # don't cut a word in half
    lines.append("")
    lines.append(trimmed)
    return "\n".join(lines)
