import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from api.ratelimit import RateLimiter
from api.services import Services
from tailoring.pdf_import import (
    PdfImportError,
    ResumeDraft,
    ResumeSection,
    SkillGroup,
    appears_in,
    extract_pdf_text,
    import_resume_pdf,
    letters,
    to_markdown,
    unverified_bullets,
)
from tailoring.resume import parse_resume


def make_pdf(lines: list[str]) -> bytes:
    """A minimal valid one-page PDF with these text lines (no extra library needed)."""
    text = " ".join(f"({line}) Tj T*" for line in lines)
    content = f"BT /F1 11 Tf 50 750 Td 14 TL {text} ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        "/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return out


LINES = [
    "ROHAN MEHTA",
    "rohan.mehta@example.com | github.com/rohan-mehta",
    "EDUCATION",
    "B.Tech in Computer Science and Engineering | IIIT Pune | 2022 - 2026 | CGPA: 8.42/10",
    "TECHNICAL SKILLS",
    "Languages: Python, SQL",
    "PROJECTS",
    "Repo Analyzer | FastAPI, ChromaDB",
    "- Built a RAG assistant over GitHub repositories for semantic search and",
    "documentation support across many large codebases with cost predic-",
    "tion and explanation agents.",
    "- Implemented a pipeline to clone, filter and index repositories.",
]

GOOD_DRAFT = ResumeDraft(
    name="Rohan Mehta",
    contact=["rohan.mehta@example.com", "github.com/rohan-mehta"],
    education=[
        "B.Tech in Computer Science and Engineering | IIIT Pune | 2022 - 2026 | CGPA: 8.42/10"
    ],
    skills=[SkillGroup(category="Languages", items=["Python", "SQL"])],
    sections=[
        ResumeSection(
            title="Project: Repo Analyzer | FastAPI, ChromaDB",
            bullets=[
                "Built a RAG assistant over GitHub repositories for semantic search and "
                "documentation support across many large codebases with cost prediction "
                "and explanation agents.",
                "Implemented a pipeline to clone, filter and index repositories.",
            ],
        )
    ],
)


def test_extracts_text_from_a_pdf():
    text, pages = extract_pdf_text(make_pdf(LINES))
    assert pages == 1
    assert "Repo Analyzer" in text and "Implemented a pipeline" in text


def test_damaged_pdf_gets_a_clear_message():
    with pytest.raises(PdfImportError, match="could not be read"):
        extract_pdf_text(b"%PDF-1.4 this is not really a pdf at all")


def test_rejects_non_pdf_and_nearly_empty_pdf():
    with pytest.raises(PdfImportError, match="doesn't look like a PDF"):
        extract_pdf_text(b"hello, this is a text file")
    with pytest.raises(PdfImportError, match="scanned image"):
        extract_pdf_text(make_pdf(["Hi"]))


def test_letters_rejoin_hyphenated_line_breaks():
    assert letters("Cost Predic-\ntor, and Explanation.") == "costpredictorandexplanation"


def test_appears_in_ignores_layout_but_not_changed_words():
    source = letters("Built a RAG\nassistant over\nGitHub repositories.")
    assert appears_in("Built a RAG assistant over GitHub repositories.", source)
    assert not appears_in("Built a RAG assistant over many GitHub repositories.", source)


def test_bold_text_with_lost_spaces_still_verifies():
    """Real case from a resume PDF: spaces vanish around bold words and numbers."""
    source = letters("Built anXGBoost classifierachieving0.979 ROC-AUCand0.88 PR-AUC; tuned")
    assert appears_in("Built an XGBoost classifier achieving 0.979 ROC-AUC and 0.88 PR-AUC", source)
    assert not appears_in("Built an XGBoost classifier achieving 0.99 ROC-AUC", source)


def test_verified_draft_has_no_warnings_and_reworded_bullet_is_flagged():
    text, _ = extract_pdf_text(make_pdf(LINES))
    assert unverified_bullets(GOOD_DRAFT, text) == []

    altered = GOOD_DRAFT.model_copy(deep=True)
    altered.sections[0].bullets[1] = "Engineered a scalable pipeline to index repositories."
    assert unverified_bullets(altered, text) == [altered.sections[0].bullets[1]]


def test_markdown_output_is_readable_by_the_resume_parser():
    resume = parse_resume(to_markdown(GOOD_DRAFT))
    assert resume.name == "Rohan Mehta"
    assert resume.contact == ["rohan.mehta@example.com | github.com/rohan-mehta"]
    assert resume.skills == {"Languages": ["Python", "SQL"]}
    assert [b.section for b in resume.bullets] == [
        "Education",
        "Project: Repo Analyzer | FastAPI, ChromaDB",
        "Project: Repo Analyzer | FastAPI, ChromaDB",
    ]


def test_education_parts_may_be_reordered_but_not_changed():
    text, _ = extract_pdf_text(make_pdf(LINES))
    reordered = GOOD_DRAFT.model_copy(deep=True)
    reordered.education[0] = (
        "IIIT Pune | B.Tech in Computer Science and Engineering | CGPA: 8.42/10 | 2022 - 2026"
    )
    assert unverified_bullets(reordered, text) == []


def test_changed_email_or_grade_is_flagged():
    text, _ = extract_pdf_text(make_pdf(LINES))
    wrong = GOOD_DRAFT.model_copy(deep=True)
    wrong.contact[0] = "rohan.mehta@gmail.com"
    wrong.education[0] = wrong.education[0].replace("8.42", "9.42")
    assert unverified_bullets(wrong, text) == [wrong.contact[0], wrong.education[0]]


def test_import_resume_pdf_end_to_end():
    markdown, unverified = import_resume_pdf(make_pdf(LINES), lambda system, prompt: GOOD_DRAFT)
    assert markdown.startswith("# Rohan Mehta\nrohan.mehta@example.com | github.com/rohan-mehta")
    assert "## Education\n- B.Tech" in markdown
    assert unverified == []


def test_upload_endpoint_returns_markdown_for_review():
    services = Services(None, lambda system, prompt, schema, temperature: GOOD_DRAFT)
    app = create_app(pool=object(), services=services, llm_limiter=RateLimiter(100, 60))
    with TestClient(app) as client:
        ok = client.post(
            "/users/anjali/resume/pdf",
            files={"file": ("resume.pdf", make_pdf(LINES), "application/pdf")},
        )
        bad = client.post(
            "/users/anjali/resume/pdf",
            files={"file": ("resume.pdf", b"not a pdf", "application/pdf")},
        )
    assert ok.status_code == 200
    body = ok.json()
    assert body["bullets"] == 3 and body["skills"] == 2 and body["unverified"] == []
    assert body["markdown"].startswith("# Rohan Mehta\n")
    assert bad.status_code == 422 and "PDF" in bad.json()["detail"]
