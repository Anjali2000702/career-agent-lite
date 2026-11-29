"""Tailor a resume to one job with the LLM, then keep only what passes grounding."""

from collections.abc import Callable
from dataclasses import dataclass, field

from pydantic import BaseModel, Field

from tailoring.grounding import problems_with
from tailoring.resume import Resume

SYSTEM_PROMPT = """You tailor a candidate's resume to one job posting.

You may:
- Reword a bullet so the parts relevant to this job come first.
- Use the job's wording for something the bullet ALREADY shows (e.g. "semantic search"
  for "vector search"), when it is genuinely the same thing.
- Order the skills so the most relevant come first.

You must never:
- Add a skill, tool, technology, number, metric, employer or achievement that is not
  already in the resume. If the job wants something the resume doesn't show, leave it out.
- Change any number.

Return:
- "headline": one line positioning the candidate for this job, using only resume facts.
- "skills": the candidate's existing skills, most relevant first (at most 15), spelled as
  in the resume.
- "edits": only bullets worth changing, each with its bullet_id and the rewritten text.
  Keep each bullet about the same length.
"""


class BulletEdit(BaseModel):
    bullet_id: str
    rewritten: str


class TailoredDraft(BaseModel):
    headline: str
    skills: list[str] = Field(default_factory=list)
    edits: list[BulletEdit] = Field(default_factory=list)


@dataclass
class EditResult:
    bullet_id: str
    section: str
    original: str
    rewritten: str
    accepted: bool
    problems: list[str]


@dataclass
class TailorResult:
    headline: str | None
    headline_problems: list[str]
    skills: list[str]
    rejected_skills: list[str]
    edits: list[EditResult] = field(default_factory=list)

    @property
    def rejected_edits(self) -> list[EditResult]:
        return [e for e in self.edits if not e.accepted]


DraftGenerator = Callable[[str, str], TailoredDraft]


def build_prompt(resume: Resume, job_title: str, job_company: str, job_text: str) -> str:
    lines = ["RESUME SKILLS:"]
    lines += [f"- {category}: {', '.join(items)}" for category, items in resume.skills.items()]
    lines.append("\nRESUME BULLETS:")
    lines += [f"[{b.bullet_id}] ({b.section}) {b.text}" for b in resume.bullets]
    lines.append(f"\nJOB: {job_title} at {job_company}\n{job_text}")
    return "\n".join(lines)


def check_draft(draft: TailoredDraft, resume: Resume, job_text: str) -> TailorResult:
    """Accept only grounded changes. Everything rejected is reported with the reason."""
    known_skills = {s.lower(): s for s in resume.all_skills}
    skills, rejected_skills = [], []
    for skill in draft.skills:
        original_spelling = known_skills.get(skill.strip().lower())
        if original_spelling and original_spelling not in skills:
            skills.append(original_spelling)
        elif not original_spelling:
            rejected_skills.append(skill.strip())

    bullets = {b.bullet_id: b for b in resume.bullets}
    edits = []
    for edit in draft.edits:
        bullet = bullets.get(edit.bullet_id.strip().upper())
        if bullet is None or edit.rewritten.strip() == bullet.text:
            continue
        problems = problems_with(bullet.text, edit.rewritten, resume.raw, job_text)
        edits.append(
            EditResult(
                bullet.bullet_id, bullet.section, bullet.text, edit.rewritten.strip(),
                accepted=not problems, problems=problems,
            )
        )  # fmt: skip

    headline_problems = problems_with("", draft.headline, resume.raw, job_text)
    # The headline may restate numbers that are in the resume, just not new ones.
    headline_problems = [
        p
        for p in headline_problems
        if not (p.startswith("adds the number") and p.split()[-1] in resume.raw)
    ]
    return TailorResult(
        headline=None if headline_problems else draft.headline.strip(),
        headline_problems=headline_problems,
        skills=skills,
        rejected_skills=rejected_skills,
        edits=edits,
    )


def tailor_resume(
    resume: Resume, job_title: str, job_company: str, job_text: str, generate: DraftGenerator
) -> TailorResult:
    draft = generate(SYSTEM_PROMPT, build_prompt(resume, job_title, job_company, job_text))
    return check_draft(draft, resume, job_text)


def to_markdown(result: TailorResult, job_title: str, job_company: str) -> str:
    """A review page: every change side by side, plus everything that was rejected."""
    out = [f"# Resume tailored for: {job_title} at {job_company}", ""]
    if result.headline:
        out += ["## Headline", result.headline, ""]
    out += ["## Skills (most relevant first)", ", ".join(result.skills), ""]
    out.append("## Changed bullets")
    accepted = [e for e in result.edits if e.accepted]
    for edit in accepted or []:
        out += [
            f"**{edit.section}**",
            f"- Before: {edit.original}",
            f"- After: {edit.rewritten}",
            "",
        ]
    if not accepted:
        out += ["(none)", ""]
    if result.rejected_edits or result.rejected_skills or result.headline_problems:
        out += ["## Rejected by the grounding check (not used)"]
        for edit in result.rejected_edits:
            out += [f"- {edit.rewritten}", f"  - Why: {'; '.join(edit.problems)}"]
        for skill in result.rejected_skills:
            out.append(f"- Skill '{skill}': not in your resume")
        if result.headline_problems:
            out.append(f"- Headline: {'; '.join(result.headline_problems)}")
    return "\n".join(out) + "\n"
