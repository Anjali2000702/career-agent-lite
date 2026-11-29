from pathlib import Path

from tailoring.grounding import added_terms, new_numbers, problems_with, skill_terms
from tailoring.resume import parse_resume
from tailoring.tailor import BulletEdit, TailoredDraft, check_draft, to_markdown

RESUME = """# Test
## Skills
- Languages: Python, SQL
- Tools: FastAPI, PostgreSQL, Docker
## Project: Repo Analyzer | FastAPI, ChromaDB
- Built a RAG assistant over GitHub repositories for semantic search.
- Indexed 500 repositories with 0.91 recall.
"""

JOB = """We are hiring an ML Engineer.
You will build agents with PyTorch, Kubernetes and AWS.
Experience with Python and semantic search is a plus."""


def test_parse_resume_reads_skills_and_numbers_bullets():
    resume = parse_resume(RESUME)
    assert resume.skills == {
        "Languages": ["Python", "SQL"],
        "Tools": ["FastAPI", "PostgreSQL", "Docker"],
    }
    assert [b.bullet_id for b in resume.bullets] == ["B1", "B2"]
    assert resume.bullets[0].section == "Project: Repo Analyzer | FastAPI, ChromaDB"


def test_real_resume_file_parses_if_present():
    path = Path("data/private/resume.md")
    if path.exists():  # only on your laptop; the file is never committed
        resume = parse_resume(path.read_text(encoding="utf-8"))
        assert resume.bullets and resume.all_skills


def test_skill_terms_finds_tools_in_a_job_posting():
    terms = skill_terms(JOB)
    assert {"pytorch", "kubernete", "aws", "python"} <= terms  # normalized forms
    assert "engineer" not in terms  # capitalised in "ML Engineer", but not a skill


def test_rephrasing_with_existing_facts_passes():
    original = parse_resume(RESUME).bullets[0].text
    rewritten = "Built a retrieval (RAG) assistant for semantic search over GitHub repos."
    assert problems_with(original, rewritten, RESUME, JOB) == []


def test_copying_a_tool_from_the_job_is_caught():
    rewritten = "Built a RAG assistant with PyTorch on AWS for semantic search."
    assert added_terms(rewritten, RESUME, JOB) == ["PyTorch", "AWS"]


def test_invented_tool_not_in_job_or_resume_is_caught():
    rewritten = "Built a RAG assistant on Snowflake for semantic search."
    assert added_terms(rewritten, RESUME, JOB) == ["Snowflake"]


def test_new_or_changed_numbers_are_caught():
    assert new_numbers(
        "Indexed 500 repositories with 0.91 recall.", "Indexed 5,000 repos with 0.95 recall."
    ) == ["5,000", "0.95"]
    assert new_numbers("Indexed 500 repositories.", "Indexed 500 repos.") == []


def test_check_draft_keeps_grounded_edits_and_rejects_the_rest():
    resume = parse_resume(RESUME)
    draft = TailoredDraft(
        headline="Python engineer building RAG and semantic search systems.",
        skills=["python", "Kubernetes", "FastAPI", "Python"],
        edits=[
            BulletEdit(
                bullet_id="B1",
                rewritten="Built a RAG assistant for semantic search over GitHub repositories.",
            ),
            BulletEdit(
                bullet_id="b2", rewritten="Indexed 500 repositories on Kubernetes with 0.91 recall."
            ),
            BulletEdit(bullet_id="B9", rewritten="Not a real bullet."),
        ],
    )
    result = check_draft(draft, resume, JOB)

    assert result.skills == ["Python", "FastAPI"]  # resume spelling, no repeats
    assert result.rejected_skills == ["Kubernetes"]
    assert [(e.bullet_id, e.accepted) for e in result.edits] == [("B1", True), ("B2", False)]
    assert "Kubernetes" in result.edits[1].problems[0]
    assert result.headline == "Python engineer building RAG and semantic search systems."


def test_headline_with_invented_tool_is_dropped():
    resume = parse_resume(RESUME)
    result = check_draft(TailoredDraft(headline="PyTorch ML engineer."), resume, JOB)
    assert result.headline is None and result.headline_problems


def test_review_page_shows_changes_and_rejections():
    resume = parse_resume(RESUME)
    draft = TailoredDraft(
        headline="Python engineer.",
        skills=["Python", "AWS"],
        edits=[BulletEdit(bullet_id="B2", rewritten="Indexed 900 repositories with 0.91 recall.")],
    )
    page = to_markdown(check_draft(draft, resume, JOB), "ML Engineer", "Acme")
    assert "# Resume tailored for: ML Engineer at Acme" in page
    assert "adds the number 900" in page
    assert "Skill 'AWS': not in your resume" in page


def test_bullets_pasted_from_word_are_read():
    resume = parse_resume("## Projects\n\u2022 Built a parser.\n* Wrote tests.\n- Shipped it.\n")
    assert [b.text for b in resume.bullets] == ["Built a parser.", "Wrote tests.", "Shipped it."]
