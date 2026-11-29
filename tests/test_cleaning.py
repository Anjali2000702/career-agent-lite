from datetime import UTC, datetime, timedelta

from cleaning.flags import (
    JobFacts,
    compute_flags,
    describe_flag,
    role_key,
)

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def facts(uid, title="Software Engineer 3", location="Gurugram", days_ago=5, active=True,
          description="x" * 1000, first_seen_days_ago=None, last_seen_days_ago=0):  # fmt: skip
    return JobFacts(
        uid=uid,
        company="MongoDB",
        title=title,
        location=location,
        description=description,
        posted_at=NOW - timedelta(days=days_ago) if days_ago is not None else None,
        first_seen_at=NOW - timedelta(days=first_seen_days_ago or days_ago or 0),
        last_seen_at=NOW - timedelta(days=last_seen_days_ago),
        is_active=active,
    )


def test_role_key_ignores_case_punctuation_and_spacing():
    assert role_key(facts("a", title="Software Engineer 3")) == role_key(
        facts("b", title="software  engineer-3")
    )


def test_duplicates_keep_the_newest_posting():
    flags = compute_flags([facts("old", days_ago=20), facts("new", days_ago=2)], NOW)
    assert flags["new"].duplicate_of is None
    assert flags["old"].duplicate_of == "new"
    assert flags["old"].duplicate_count == flags["new"].duplicate_count == 2


def test_same_title_in_different_cities_is_not_a_duplicate():
    flags = compute_flags([facts("a", location="Gurugram"), facts("b", location="Pune")], NOW)
    assert flags["a"].duplicate_of is None and flags["b"].duplicate_of is None


def test_stale_vague_and_mass_posted_flags():
    jobs = [facts(f"m{n}", days_ago=n + 1) for n in range(3)]  # 3 identical postings
    jobs.append(facts("old", title="Data Engineer", days_ago=200))
    jobs.append(facts("short", title="ML Engineer", description="Join us!"))
    flags = compute_flags(jobs, NOW)
    assert "mass_posted" in flags["m0"].ghost_flags
    assert flags["old"].ghost_flags == ["stale"]
    assert flags["short"].ghost_flags == ["vague"]


def test_reposted_role_is_flagged():
    closed = facts("v1", days_ago=50, active=False, last_seen_days_ago=10)
    reopened = facts("v2", days_ago=3)
    flags = compute_flags([closed, reopened], NOW)
    assert "reposted" in flags["v2"].ghost_flags
    assert "v1" not in flags  # inactive jobs get no flags


def test_board_date_missing_falls_back_to_first_seen():
    job = facts("x", days_ago=None, first_seen_days_ago=200)
    assert compute_flags([job], NOW)["x"].ghost_flags == ["stale"]


def test_describe_flag_wording():
    assert describe_flag("stale", 94) == "open 94 days, may no longer be hiring"
    assert "collecting resumes" in describe_flag("mass_posted")


def test_two_signals_make_a_job_a_likely_ghost():
    from matching.models import Candidate
    from matching.rules import exclusion_reason
    from memory.models import Preferences

    job = Candidate(
        uid="g:1", title="ML Engineer", company="Acme", location="Pune",
        workplace_type=None, url="u", description="", ghost_flags=["stale", "vague"], days_open=90,
    )  # fmt: skip
    reason = exclusion_reason(Preferences(), job)
    assert reason.startswith("likely ghost listing")
    job.ghost_flags = ["stale"]
    assert exclusion_reason(Preferences(), job) is None  # one signal: warning only
    assert job.warnings == ["open 90 days, may no longer be hiring"]
