import io

from docx import Document
from pypdf import PdfReader

from tailoring.document import build_document, render_docx, render_pdf
from tailoring.resume import parse_resume
from tailoring.tailor import BulletEdit, TailoredDraft, check_draft

RESUME = """# Rohan Mehta
rohan@example.com | github.com/rohan
## Skills
- Languages: Java, Python, SQL
- Tools: Docker, FastAPI, PostgreSQL
## Project: Repo Analyzer | FastAPI, ChromaDB
- Built a RAG assistant over GitHub repositories for semantic search.
- Implemented a pipeline to clone, filter and index repositories.
## Education
- B.Tech in Computer Science and Engineering, 2022 - 2026
"""
JOB = "ML Engineer. Build retrieval systems in Python with PyTorch."
GOOD_B1 = "Built a RAG assistant for semantic search over GitHub repositories."
BAD_B2 = "Implemented a PyTorch pipeline to index repositories."  # adds PyTorch


def tailored():
    resume = parse_resume(RESUME)
    draft = TailoredDraft(
        headline="Python engineer building retrieval systems.",
        skills=["Python", "FastAPI", "Kubernetes"],  # Kubernetes is not in the resume
        edits=[
            BulletEdit(bullet_id="B1", rewritten=GOOD_B1),
            BulletEdit(bullet_id="B2", rewritten=BAD_B2),
        ],
    )
    return resume, check_draft(draft, resume, JOB)


def test_parse_reads_optional_name_and_contact():
    resume = parse_resume(RESUME)
    assert resume.name == "Rohan Mehta"
    assert resume.contact == ["rohan@example.com | github.com/rohan"]
    assert len(resume.bullets) == 3  # education bullet included, so it appears in the file


def test_document_applies_only_accepted_edits_and_orders_skills():
    resume, result = tailored()
    doc = build_document(resume, result)
    assert doc.skills[0] == ("Languages", ["Python", "Java", "SQL"])  # most relevant first
    assert doc.skills[1] == ("Tools", ["FastAPI", "Docker", "PostgreSQL"])
    project = doc.sections[0]
    assert project.bullets[0].startswith("Built a RAG assistant for semantic search")  # accepted
    assert project.bullets[1] == "Implemented a pipeline to clone, filter and index repositories."
    assert all("Kubernetes" not in items for _, items in doc.skills)


def test_pdf_contains_the_tailored_resume_as_real_text():
    resume, result = tailored()
    data = render_pdf(build_document(resume, result))
    assert data.startswith(b"%PDF")
    text = "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)
    assert "Rohan Mehta" in text and "PROJECTS" in text and "EDUCATION" in text
    assert "semantic search over GitHub" in text.replace("\n", " ")
    assert "PyTorch" not in text  # the rejected edit never reaches the file


def test_docx_contains_the_tailored_resume():
    resume, result = tailored()
    data = render_docx(build_document(resume, result))
    text = "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)
    assert "Rohan Mehta" in text and "Projects" in text
    assert "Languages: Python, Java, SQL" in text
    assert "PyTorch" not in text and "Kubernetes" not in text


def test_resume_without_header_still_renders():
    resume = parse_resume(
        "## Skills\n- Languages: Python\n## Research\n- Wrote a paper on retrieval.\n"
    )
    _, result = tailored()
    data = render_pdf(build_document(resume, check_draft(TailoredDraft(headline=""), resume, JOB)))
    assert data.startswith(b"%PDF")


def test_untitled_section_is_not_labelled_twice():
    resume, result = tailored()
    data = render_docx(build_document(resume, result))
    texts = [p.text for p in Document(io.BytesIO(data)).paragraphs]
    assert texts.count("Education") == 1  # the heading only


def test_education_comes_right_after_the_header():
    resume, result = tailored()
    data = render_pdf(build_document(resume, result))
    text = PdfReader(io.BytesIO(data)).pages[0].extract_text()
    assert text.index("EDUCATION") < text.index("TECHNICAL SKILLS") < text.index("PROJECTS")
