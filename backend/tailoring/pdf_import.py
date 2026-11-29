"""Turn an uploaded PDF resume into our resume markdown, with every bullet verified.

1. pypdf extracts the text (no AI).
2. The LLM only ORGANIZES it into skills + sections + bullets, copying bullets exactly.
3. Plain code checks every bullet really appears in the PDF text. The resume is the
   source of truth the grounding check compares against, so it must not be altered.
"""

import io
import re
from collections.abc import Callable

from pydantic import BaseModel, Field
from pypdf import PdfReader

MAX_BYTES = 2 * 1024 * 1024  # 2 MB is plenty for a text resume
MAX_PAGES = 5
MIN_TEXT_CHARS = 200  # less than this usually means a scanned image, not text


class PdfImportError(ValueError):
    """A problem the user can fix (wrong file, scanned image, too long)."""


class SkillGroup(BaseModel):
    category: str
    items: list[str] = Field(default_factory=list)


class ResumeSection(BaseModel):
    title: str  # e.g. "Project: AI Database Copilot | FastAPI, React"
    bullets: list[str] = Field(default_factory=list)


class ResumeDraft(BaseModel):
    name: str = ""
    contact: list[str] = Field(default_factory=list)  # email, phone, links, as written
    education: list[str] = Field(default_factory=list)  # one line per degree
    skills: list[SkillGroup] = Field(default_factory=list)
    sections: list[ResumeSection] = Field(default_factory=list)


SYSTEM_PROMPT = """You convert resume text (extracted from a PDF) into a structure.

Return:
- "name": the person's name.
- "contact": each contact item exactly as written (email, phone, LinkedIn, GitHub,
  portfolio), one item per entry.
- "education": one line per degree or school: degree | institution | location | years |
  grade. Each part copied exactly, with " | " between parts. PDF text often glues
  neighbouring columns together (e.g. "Pune Pune, Maharashtra" is the institution's
  last word followed by its location); split them into separate parts.
- "skills": skill groups exactly as listed in the resume (category + items).
- "sections": one section per project, job, research item or achievement list, each with
  a short title (e.g. "Project: <name> | <tech>", "Experience: <role> at <company>",
  "Research", "Achievements") and its bullet points.

Rules:
- Copy every bullet, contact item and education detail WORD FOR WORD. Do not reword,
  shorten, summarize or fix grammar.
- Only repair PDF artifacts: join a bullet that was split across lines, and join a word
  split by a hyphen at a line end (e.g. "Predic-" + "tor" -> "Predictor").
- Education goes only in "education", not in "sections".
- Do not add anything that is not in the text.
"""

DraftGenerator = Callable[[str, str], ResumeDraft]


def extract_pdf_text(data: bytes) -> tuple[str, int]:
    """Text of the PDF and its page count. Raises PdfImportError with a clear message."""
    if len(data) > MAX_BYTES:
        raise PdfImportError("The file is larger than 2 MB.")
    if not data.startswith(b"%PDF"):
        raise PdfImportError("This doesn't look like a PDF file.")
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = len(reader.pages)
        text = "\n".join(page.extract_text() or "" for page in reader.pages[:MAX_PAGES])
    except Exception as error:  # damaged or encrypted PDFs raise many different errors
        raise PdfImportError(
            "The PDF could not be read. Is it damaged or password-protected?"
        ) from error
    if pages > MAX_PAGES:
        raise PdfImportError(f"The PDF has {pages} pages; a resume should be at most 5.")
    if len(text.strip()) < MIN_TEXT_CHARS:
        raise PdfImportError(
            "Almost no text found. If this is a scanned image, export the resume as a "
            "text PDF from Word or Google Docs instead."
        )
    return text, pages


def letters(text: str) -> str:
    """Only lowercase letters and digits, everything else removed.

    PDFs lose spaces around bold text ("anXGBoost classifierachieving0.979") and split
    words at line ends ("Predic-\ntor"). Comparing letters only makes layout irrelevant,
    while any changed, added or removed word still breaks the match.
    """
    text = re.sub(r"-\s*\n\s*", "", text.lower())  # rejoin "predic-\ntor"
    return "".join(re.findall(r"[a-z0-9]", text))


def appears_in(bullet: str, source_letters: str) -> bool:
    """True if the bullet's exact letters appear, in order, in the PDF text."""
    target = letters(bullet)
    return not target or target in source_letters


def parts_appear_in(line: str, source_letters: str) -> bool:
    """Each "|", "," or ";" separated part appears in the PDF, in any order.

    Education is often spread over two lines in the PDF (institution / degree, years,
    grade); joining it into one line can reorder the parts, which is fine. A changed
    part (a wrong CGPA, a different year) still fails.
    """
    return all(appears_in(part, source_letters) for part in re.split(r"[|;,]", line))


def unverified_bullets(draft: ResumeDraft, pdf_text: str) -> list[str]:
    """Lines that can't be found in the PDF (possibly altered by the AI).

    Bullets must appear word for word. The name, contact items and education lines are
    checked part by part. A wrong email or a changed CGPA is caught just like an
    invented achievement.
    """
    source = letters(pdf_text)
    details = [draft.name, *draft.contact, *draft.education]
    bullets = [b for s in draft.sections for b in s.bullets]
    return [line for line in details if line.strip() and not parts_appear_in(line, source)] + [
        line for line in bullets if line.strip() and not appears_in(line, source)
    ]


def to_markdown(draft: ResumeDraft) -> str:
    """Our resume format, readable by tailoring.resume.parse_resume."""
    lines = []
    if draft.name.strip():
        lines.append(f"# {draft.name.strip()}")
        if draft.contact:
            lines.append(" | ".join(item.strip() for item in draft.contact if item.strip()))
        lines.append("")
    if draft.education:
        lines.append("## Education")
        lines += [f"- {line.strip()}" for line in draft.education if line.strip()]
        lines.append("")
    lines.append("## Skills")
    lines += [f"- {g.category}: {', '.join(g.items)}" for g in draft.skills if g.items]
    for section in draft.sections:
        if section.bullets:
            lines += ["", f"## {section.title}"]
            lines += [f"- {bullet.strip()}" for bullet in section.bullets]
    return "\n".join(lines) + "\n"


def import_resume_pdf(data: bytes, generate: DraftGenerator) -> tuple[str, list[str]]:
    """PDF bytes -> (markdown for the user to review, bullets that couldn't be verified)."""
    text, _pages = extract_pdf_text(data)
    draft = generate(SYSTEM_PROMPT, f"RESUME TEXT:\n{text}")
    return to_markdown(draft), unverified_bullets(draft, text)
