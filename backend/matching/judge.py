"""The final step: an LLM reads the shortlist and judges each job, with reasons.

Rules and search decide what's *possible*; this step decides what's *good*.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from matching.models import Candidate
from memory.models import Preferences

Label = Literal["strong fit", "fit", "stretch", "not a fit"]
LABEL_ORDER = {"strong fit": 0, "fit": 1, "stretch": 2, "not a fit": 3}

INTRO_CHARS = 500  # the start of a description: what the role is
REQUIREMENTS_CHARS = 900  # the "what you need" part: where fit is really decided
REQUIREMENTS_HEADING = re.compile(
    r"requirements|qualifications|what you.ll need|what we.re looking for|you have|"
    r"you should have|about you|who you are|must have|skills|experience",
    re.IGNORECASE,
)

SYSTEM_PROMPT = """You help a job seeker decide which roles fit them.

You get their PREFERENCES and a list of JOBS (each with an id like J1). Judge every job.

Labels:
- "strong fit": matches their roles, level and interests well, and nothing in it is a problem.
- "fit": a good match with a minor gap.
- "stretch": worth a look but a real gap (e.g. asks for more experience than they have).
- "not a fit": clearly wrong (wrong field, far too senior, unrelated work).

For each job:
- "reason": one short sentence naming specific facts from the job that drove the label.
- "to_check": one short thing they should verify before applying, e.g. required years
  of experience, team, or anything unclear in the posting.

Rules:
- Judge only against what the preferences say. Do not assume skills they didn't state.
- Use only facts in the job text, never outside knowledge about the company.
  If something isn't stated, say so in to_check.
- Location and workplace were already checked: every job listed is in a place the user
  accepts. Do not lower a label because a role is on-site, hybrid or remote.
- Seniority matters: for an intern or entry-level search, roles asking for several years
  of experience are a "stretch" at best.
- Return exactly one judgement per job id, using the ids given.
"""


class JobJudgement(BaseModel):
    job_id: str  # "J1", "J2", ... as given in the prompt
    label: Label
    reason: str
    to_check: str


class Judgements(BaseModel):
    judgements: list[JobJudgement]


@dataclass
class Recommendation:
    candidate: Candidate
    label: Label
    reason: str
    to_check: str


JudgeGenerator = Callable[[str, str], Judgements]  # (system, prompt) -> Judgements


def key_parts(description: str) -> str:
    """The intro plus the requirements section, which matter most for judging fit.

    Long postings often put requirements far down, after company boilerplate.
    """
    intro = description[:INTRO_CHARS]
    match = REQUIREMENTS_HEADING.search(description, INTRO_CHARS)
    if not match:
        return description[: INTRO_CHARS + REQUIREMENTS_CHARS]
    start = description.rfind("\n", 0, match.start()) + 1  # from the heading's line
    requirements = description[start : start + REQUIREMENTS_CHARS]
    return f"{intro}\n...\n{requirements}"


def places_in_words(prefs: Preferences) -> str:
    """Spell out what locations mean, so the model doesn't misread the lists.

    "Remote or Bengaluru" is stored as locations=[Bengaluru], workplace_types=[remote],
    which a model easily misreads as "prefers remote".
    """
    if not prefs.locations:
        return "Any location."
    text = f"Any role in {', '.join(prefs.locations)}"
    if "remote" in prefs.workplace_types:
        text += ", or a remote role open to India"
    return text + "."


def build_prompt(prefs: Preferences, shortlist: list[Candidate]) -> str:
    # Location, workplace and dealbreakers were enforced by the rules already.
    wanted = prefs.model_dump(include={"target_roles", "seniority", "skills", "interests"})
    lines = [
        "PREFERENCES:",
        Preferences.model_validate(wanted).model_dump_json(indent=2, exclude_defaults=True),
        f"Accepted places: {places_in_words(prefs)}",
        "",
    ]
    lines.append("JOBS:")
    for n, job in enumerate(shortlist, start=1):
        lines.append(
            f"\n[J{n}] {job.title} | {job.company} | {job.location or 'location not stated'}"
            f" | workplace: {job.workplace_type or 'not stated'}"
        )
        lines.append(key_parts(job.description))
    return "\n".join(lines)


def attach_judgements(
    shortlist: list[Candidate], judgements: Judgements
) -> tuple[list[Recommendation], list[Candidate]]:
    """Match judgements back to jobs. Returns (recommendations, jobs left unjudged).

    Model output is checked, not trusted: unknown ids and repeats are ignored, and
    any job the model skipped is reported instead of silently disappearing.
    """
    by_id = {f"J{n}": job for n, job in enumerate(shortlist, start=1)}
    recommendations: list[Recommendation] = []
    judged: set[str] = set()
    for item in judgements.judgements:
        job_id = item.job_id.strip().upper()
        if job_id not in by_id or job_id in judged:
            continue
        judged.add(job_id)
        recommendations.append(
            Recommendation(by_id[job_id], item.label, item.reason.strip(), item.to_check.strip())
        )
    unjudged = [job for job_id, job in by_id.items() if job_id not in judged]
    position = {job.uid: n for n, job in enumerate(shortlist)}
    recommendations.sort(key=lambda r: (LABEL_ORDER[r.label], position[r.candidate.uid]))
    return recommendations, unjudged


def judge_shortlist(
    prefs: Preferences, shortlist: list[Candidate], generate: JudgeGenerator
) -> tuple[list[Recommendation], list[Candidate]]:
    if not shortlist:
        return [], []
    return attach_judgements(shortlist, generate(SYSTEM_PROMPT, build_prompt(prefs, shortlist)))
