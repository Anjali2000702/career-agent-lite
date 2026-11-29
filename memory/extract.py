"""Update a user's Preferences from a new chat message, using the LLM."""

import json
from collections.abc import Callable

from memory.models import Preferences

SYSTEM_PROMPT = """You maintain a job seeker's structured job preferences.

You receive their CURRENT preferences (JSON) and a NEW MESSAGE. Return the UPDATED preferences.

Rules:
- Keep everything from CURRENT unless the new message changes or retracts it.
- Record only what the user actually says. Never guess or add things they didn't state.
- A dealbreaker is only something the user explicitly rules out ("no", "not", "never",
  "don't want", "avoid"). Preferences they merely like are not dealbreakers.
- If the user takes something back ("actually Pune is fine"), remove or update it.
- Use common names for cities (e.g. "Bengaluru" for Bangalore) and short role names.
- Workplace: "remote", "hybrid" or "onsite". Seniority: intern, entry, mid, senior, staff.
- "summary": one plain sentence restating what they want, so they can confirm it.
"""


PreferenceGenerator = Callable[[str, str], Preferences]  # (system, prompt) -> Preferences


def build_prompt(current: Preferences, message: str) -> str:
    return (
        f"CURRENT preferences:\n{current.model_dump_json(indent=2)}\n\n"
        f"NEW MESSAGE from the user:\n{message.strip()}"
    )


def _dedupe(items: list[str]) -> list[str]:
    """Strip spaces and drop repeats, ignoring case, keeping the first spelling."""
    seen: set[str] = set()
    result = []
    for item in items:
        cleaned = item.strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            result.append(cleaned)
    return result


def clean_preferences(prefs: Preferences) -> Preferences:
    """Tidy LLM output with plain rules: no blanks, no duplicates."""
    unique_breakers = {}
    for breaker in prefs.dealbreakers:
        key = (breaker.kind, breaker.value.strip().lower())
        if breaker.value.strip() and key not in unique_breakers:
            unique_breakers[key] = breaker.model_copy(update={"value": breaker.value.strip()})
    return prefs.model_copy(
        update={
            "target_roles": _dedupe(prefs.target_roles),
            "seniority": list(dict.fromkeys(prefs.seniority)),
            "locations": _dedupe(prefs.locations),
            "workplace_types": list(dict.fromkeys(prefs.workplace_types)),
            "skills": _dedupe(prefs.skills),
            "interests": _dedupe(prefs.interests),
            "dealbreakers": list(unique_breakers.values()),
            "summary": prefs.summary.strip(),
        }
    )


def update_preferences(
    current: Preferences, message: str, generate: PreferenceGenerator
) -> Preferences:
    """Merge a new message into the user's preferences."""
    updated = generate(SYSTEM_PROMPT, build_prompt(current, message))
    return clean_preferences(updated)


def describe_changes(old: Preferences, new: Preferences) -> list[str]:
    """Human-readable list of what changed, e.g. '+ locations: Pune'."""
    changes = []
    old_data, new_data = old.model_dump(), new.model_dump()
    for field, new_value in new_data.items():
        old_value = old_data[field]
        if field == "summary" or old_value == new_value:
            continue
        as_text = (lambda v: json.dumps(v, sort_keys=True)) if field == "dealbreakers" else str
        old_items = {as_text(v) for v in old_value}
        new_items = {as_text(v) for v in new_value}
        for item in new_value:
            if as_text(item) not in old_items:
                label = f"{item['value']} ({item['reason']})" if field == "dealbreakers" else item
                changes.append(f"+ {field}: {label}")
        for item in old_value:
            if as_text(item) not in new_items:
                label = item["value"] if field == "dealbreakers" else item
                changes.append(f"- {field}: {label}")
    return changes
