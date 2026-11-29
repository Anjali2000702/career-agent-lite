"""Build the tailored resume as a downloadable PDF or Word file.

The document is: the original resume, with the ACCEPTED (grounded) changes applied.
Skills keep their resume categories, but each category's items are ordered by
relevance to the job, and the most relevant category comes first.
Layout is single-column with real text: what applicant tracking systems read best.
"""

import io
from dataclasses import dataclass, field

from tailoring.resume import Resume
from tailoring.tailor import TailorResult


@dataclass
class DocSection:
    title: str
    bullets: list[str] = field(default_factory=list)


@dataclass
class TailoredDocument:
    name: str
    contact: list[str]
    headline: str | None
    skills: list[tuple[str, list[str]]]  # (category, items) in display order
    sections: list[DocSection]
    education: list[DocSection] = field(default_factory=list)  # shown before skills


def build_document(resume: Resume, result: TailorResult) -> TailoredDocument:
    rank = {skill: n for n, skill in enumerate(result.skills)}  # 0 = most relevant
    far = len(rank) + 1000  # skills the model didn't rank keep their order, after ranked ones

    groups = []
    for category, items in resume.skills.items():
        ordered = sorted(items, key=lambda item: rank.get(item, far + items.index(item)))
        best = min((rank.get(item, far) for item in items), default=far)
        groups.append((best, category, ordered))
    groups.sort(key=lambda g: g[0])  # stable: unranked categories keep resume order

    accepted = {e.bullet_id: e.rewritten for e in result.edits if e.accepted}
    sections: list[DocSection] = []
    for bullet in resume.bullets:
        if not sections or sections[-1].title != bullet.section:
            sections.append(DocSection(bullet.section))
        sections[-1].bullets.append(accepted.get(bullet.bullet_id, bullet.text))

    education = [sec for sec in sections if _group(sec.title) == "Education"]
    return TailoredDocument(
        name=resume.name,
        contact=resume.contact,
        headline=result.headline,
        skills=[(category, items) for _, category, items in groups],
        sections=[sec for sec in sections if sec not in education],
        education=education,
    )


def _split_title(title: str) -> tuple[str, str]:
    """ "Project: Repo Analyzer | FastAPI, ChromaDB" -> ("Repo Analyzer", "FastAPI, ChromaDB")."""
    main, _, tech = title.partition("|")
    for prefix in ("Project:", "Experience:"):
        if main.strip().startswith(prefix):
            main = main.strip()[len(prefix) :]
    return main.strip(), tech.strip()


def _group(title: str) -> str:
    """Heading a section belongs under: "Project: X | Y" -> "Projects", "Research" -> "Research"."""
    prefix = title.split(":")[0].strip() if ":" in title else title.strip()
    return {"Project": "Projects", "Experience": "Experience"}.get(prefix, prefix)


def render_pdf(doc: TailoredDocument) -> bytes:
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer

    buffer = io.BytesIO()
    pdf = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
        topMargin=13 * mm, bottomMargin=13 * mm, title=f"{doc.name or 'Resume'}",
    )  # fmt: skip
    body = ParagraphStyle("body", fontName="Helvetica", fontSize=10.5, leading=13.5)
    name = ParagraphStyle("name", fontName="Helvetica-Bold", fontSize=17, leading=21, alignment=1)
    small = ParagraphStyle("small", parent=body, fontSize=9.5, alignment=1)
    head = ParagraphStyle(
        "head", fontName="Helvetica-Bold", fontSize=11.5, leading=15, spaceBefore=7
    )
    bullet = ParagraphStyle("bullet", parent=body, leftIndent=12, bulletIndent=2)

    def section(title: str) -> list:
        line = HRFlowable(width="100%", thickness=0.6, color=colors.black, spaceAfter=3)
        return [Paragraph(escape(title.upper()), head), line]

    story: list = []
    if doc.name:
        story.append(Paragraph(escape(doc.name), name))
    for line in doc.contact:
        story.append(Paragraph(escape(line), small))
    if doc.headline:
        story += [Spacer(1, 4), Paragraph(f"<i>{escape(doc.headline)}</i>", small)]
    for sec in doc.education:  # education first, as on most student resumes
        story += section("Education")
        story += [Paragraph(escape(b), bullet, bulletText="\u2022") for b in sec.bullets]
    story += section("Technical Skills")
    for category, items in doc.skills:
        story.append(Paragraph(f"<b>{escape(category)}:</b> {escape(', '.join(items))}", body))
    previous_group = None
    for sec in doc.sections:
        group = _group(sec.title)
        if group != previous_group:  # "Project", "Experience", ... heading once per group
            story += section(group)
            previous_group = group
        title, tech = _split_title(sec.title)
        if title != group:  # "Education" under EDUCATION needs no second label
            label = f"<b>{escape(title)}</b>" + (f" | {escape(tech)}" if tech else "")
            story.append(Paragraph(label, body))
        story += [Paragraph(escape(b), bullet, bulletText="\u2022") for b in sec.bullets]
    pdf.build(story)
    return buffer.getvalue()


def render_docx(doc: TailoredDocument) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    word = Document()
    style = word.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10.5)

    def centered(text: str, size: float, bold: bool = False, italic: bool = False) -> None:
        paragraph = word.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = paragraph.add_run(text)
        run.bold, run.italic, run.font.size = bold, italic, Pt(size)

    if doc.name:
        centered(doc.name, 17, bold=True)
    for line in doc.contact:
        centered(line, 9.5)
    if doc.headline:
        centered(doc.headline, 10, italic=True)

    for sec in doc.education:  # education first, as on most student resumes
        word.add_heading("Education", level=2)
        for text in sec.bullets:
            word.add_paragraph(text, style="List Bullet")

    word.add_heading("Technical Skills", level=2)
    for category, items in doc.skills:
        paragraph = word.add_paragraph()
        paragraph.add_run(f"{category}: ").bold = True
        paragraph.add_run(", ".join(items))

    previous_group = None
    for sec in doc.sections:
        group = _group(sec.title)
        if group != previous_group:
            word.add_heading(group, level=2)
            previous_group = group
        title, tech = _split_title(sec.title)
        if title != group:
            paragraph = word.add_paragraph()
            paragraph.add_run(title).bold = True
            if tech:
                paragraph.add_run(f" | {tech}")
        for text in sec.bullets:
            word.add_paragraph(text, style="List Bullet")

    buffer = io.BytesIO()
    word.save(buffer)
    return buffer.getvalue()
