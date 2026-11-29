import pytest

from matching.models import Candidate
from matching.rank import diversify, fuse
from matching.retrieve import build_keyword_query, build_query_text
from matching.rules import exclusion_reason
from memory.models import Dealbreaker, Preferences


def job(title="ML Engineer", company="Acme", location="Gurugram", workplace=None, text=""):
    return Candidate(
        uid=f"x:{title}:{company}:{location}",
        title=title,
        company=company,
        location=location,
        workplace_type=workplace,
        url="https://example.com",
        description=text,
    )


# ---------- rules ----------


def test_location_aliases_match_old_city_names():
    prefs = Preferences(locations=["Gurugram"])
    assert exclusion_reason(prefs, job(location="Gurgaon, Haryana")) is None
    assert exclusion_reason(prefs, job(location="Pune")) is not None


def test_no_location_preference_means_no_location_rule():
    assert exclusion_reason(Preferences(), job(location="Tokyo")) is None


@pytest.mark.parametrize(
    ("location", "allowed"),
    [
        ("Remote - India", True),
        ("Remote", True),
        ("Remote, APAC", True),
        ("Remote - United States", False),
        ("Remote, Canada", False),
        # Real cases from our data that slipped through the first version:
        ("Remote - Toronto", False),
        ("New York, NY, Toronto", False),
        ("New York, NY, Boston, MA", False),
    ],
)
def test_remote_jobs_must_be_open_to_india(location, allowed):
    prefs = Preferences(locations=["Gurugram"], workplace_types=["remote"])
    reason = exclusion_reason(prefs, job(location=location, workplace="remote"))
    assert (reason is None) == allowed


def test_remote_jobs_dont_count_unless_user_wants_remote():
    prefs = Preferences(locations=["Gurugram"], workplace_types=["onsite"])
    assert exclusion_reason(prefs, job(location="Remote - India", workplace="remote"))


def test_keyword_dealbreaker_checks_title_and_description_by_whole_word():
    prefs = Preferences(dealbreakers=[Dealbreaker(kind="keyword", value="crypto", reason="no")])
    assert exclusion_reason(prefs, job(text="Build crypto trading systems."))
    assert exclusion_reason(prefs, job(text="Cryptography research.")) is None


def test_location_and_company_dealbreakers():
    prefs = Preferences(
        dealbreakers=[
            Dealbreaker(kind="location", value="Bengaluru", reason="no"),
            Dealbreaker(kind="company", value="Paytm", reason="no"),
        ]
    )
    assert "Bengaluru" in exclusion_reason(prefs, job(location="Bangalore, India"))
    assert "Paytm" in exclusion_reason(prefs, job(company="Paytm"))
    assert exclusion_reason(prefs, job(location="Pune")) is None


def test_intern_search_sets_aside_senior_titles():
    prefs = Preferences(seniority=["intern"])
    assert exclusion_reason(prefs, job(title="Senior ML Engineer"))
    assert exclusion_reason(prefs, job(title="Staff Software Engineer"))
    assert exclusion_reason(prefs, job(title="Machine Learning Intern")) is None


def test_remote_or_city_keeps_onsite_jobs_in_that_city():
    """Real case: "Remote or Bengaluru" must not set aside on-site Bengaluru jobs."""
    prefs = Preferences(locations=["Bengaluru"], workplace_types=["remote"])
    assert exclusion_reason(prefs, job(location="Bengaluru, India", workplace="onsite")) is None
    assert exclusion_reason(prefs, job(location="Bengaluru", workplace="hybrid")) is None
    assert exclusion_reason(prefs, job(location="Remote - India", workplace="remote")) is None
    assert exclusion_reason(prefs, job(location="Pune", workplace="onsite"))


def test_onsite_dealbreaker_still_rules_out_onsite_in_preferred_city():
    prefs = Preferences(
        locations=["Bengaluru"],
        workplace_types=["remote", "hybrid"],
        dealbreakers=[Dealbreaker(kind="workplace_type", value="onsite", reason="no onsite")],
    )
    assert exclusion_reason(prefs, job(location="Bengaluru", workplace="onsite"))


def test_unknown_workplace_type_is_not_excluded():
    prefs = Preferences(workplace_types=["remote"])
    assert exclusion_reason(prefs, job(workplace=None)) is None
    assert exclusion_reason(prefs, job(workplace="onsite"))


# ---------- query building ----------


def test_keyword_query_drops_generic_words_and_is_safe():
    prefs = Preferences(target_roles=["ML engineer", "Backend Engineer"], interests=["LLMs!"])
    assert build_keyword_query(prefs) == "ml | backend | llms"


def test_keyword_query_cannot_inject_query_syntax():
    prefs = Preferences(interests=["search' & !(drop)"])
    assert build_keyword_query(prefs) == "search | drop"


def test_query_text_includes_roles_interests_and_summary():
    prefs = Preferences(target_roles=["ML engineer"], interests=["agents"], summary="ML roles.")
    text = build_query_text(prefs)
    assert "Roles: ML engineer" in text and "Interested in: agents" in text
    assert text.endswith("ML roles.")


# ---------- fusion and diversity ----------


def test_fusion_rewards_jobs_found_by_both_searches():
    both = job(title="both")
    both.vector_distance, both.keyword_score = 0.30, 0.5
    semantic_only = job(title="semantic")
    semantic_only.vector_distance = 0.10  # best semantic match, but no keyword hit
    keyword_only = job(title="keyword")
    keyword_only.keyword_score = 0.9

    ranked = fuse([semantic_only, keyword_only, both])

    assert ranked[0].title == "both"
    assert semantic_only.vector_rank == 1 and both.vector_rank == 2
    assert keyword_only.keyword_rank == 1 and both.keyword_rank == 2


def test_diversify_limits_jobs_per_company():
    ranked = [job(title=f"p{n}", company="Pinterest") for n in range(5)] + [
        job(title="r1", company="Reddit"),
        job(title="g1", company="GitLab"),
    ]
    picked = diversify(ranked, limit=4, per_company=2)
    assert [j.title for j in picked] == ["p0", "p1", "r1", "g1"]


def test_diversify_tops_up_when_few_companies():
    ranked = [job(title=f"p{n}", company="Pinterest") for n in range(5)]
    picked = diversify(ranked, limit=4, per_company=2)
    assert [j.title for j in picked] == ["p0", "p1", "p2", "p3"]
