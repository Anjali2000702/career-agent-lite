import pytest

from ingestion.filters import is_tech_role


@pytest.mark.parametrize(
    "title",
    [
        "Senior Software Engineer, Backend",
        "Machine Learning Engineer",
        "Staff ML Engineer",
        "AI Engineer - LLM Platform",
        "Data Scientist II",
        "Full-Stack Developer",
        "Site Reliability Engineer (SRE)",
    ],
)
def test_keeps_tech_roles(title):
    assert is_tech_role(title)


@pytest.mark.parametrize(
    "title",
    [
        "Account Executive, Enterprise",
        "Sales Engineer",
        "AI Sales Specialist",
        "Product Marketing Manager",
        "Senior Corporate Counsel",
        "Collection Manager (Frontend)",
        "Office Manager",
        "Email Campaign Manager",  # "ai" inside "Email" must not count as AI
    ],
)
def test_rejects_non_tech_roles(title):
    assert not is_tech_role(title)
