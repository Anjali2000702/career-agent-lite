from matching.judge import (
    INTRO_CHARS,
    JobJudgement,
    Judgements,
    attach_judgements,
    build_prompt,
    judge_shortlist,
    key_parts,
)
from matching.models import Candidate
from memory.models import Dealbreaker, Preferences


def job(n, description="Build things."):
    return Candidate(
        uid=f"g:{n}",
        title=f"Engineer {n}",
        company="Acme",
        location="Bengaluru",
        workplace_type=None,
        url="https://example.com",
        description=description,
    )


def judgement(job_id, label, reason="r", to_check="c"):
    return JobJudgement(job_id=job_id, label=label, reason=reason, to_check=to_check)


def test_key_parts_keeps_intro_and_jumps_to_requirements():
    boilerplate = "About us. " * 200  # long company text
    text = "We build search.\n" + boilerplate + "\nRequirements\n3+ years of Python."
    parts = key_parts(text)
    assert parts.startswith("We build search.")
    assert "Requirements\n3+ years of Python." in parts
    assert len(parts) < len(text)


def test_key_parts_without_requirements_heading_takes_the_start():
    text = "x" * 5000
    assert key_parts(text) == "x" * (INTRO_CHARS + 900)


def test_prompt_numbers_jobs_and_leaves_out_dealbreakers():
    prefs = Preferences(
        target_roles=["ML engineer"],
        dealbreakers=[Dealbreaker(kind="keyword", value="crypto", reason="no")],
    )
    prompt = build_prompt(prefs, [job(1), job(2)])
    assert "[J1] Engineer 1 | Acme | Bengaluru" in prompt
    assert "[J2] Engineer 2" in prompt
    assert '"ML engineer"' in prompt
    assert "crypto" not in prompt  # already enforced by rules; keeps the prompt focused


def test_attach_sorts_by_label_then_original_order():
    shortlist = [job(1), job(2), job(3)]
    recs, unjudged = attach_judgements(
        shortlist,
        Judgements(
            judgements=[
                judgement("J1", "stretch"),
                judgement("J2", "strong fit"),
                judgement("J3", "strong fit"),
            ]
        ),
    )
    assert [(r.candidate.uid, r.label) for r in recs] == [
        ("g:2", "strong fit"),
        ("g:3", "strong fit"),
        ("g:1", "stretch"),
    ]
    assert unjudged == []


def test_attach_ignores_unknown_and_repeated_ids_and_reports_skipped_jobs():
    shortlist = [job(1), job(2)]
    recs, unjudged = attach_judgements(
        shortlist,
        Judgements(
            judgements=[
                judgement("j1", "fit"),  # lowercase id still accepted
                judgement("J1", "strong fit"),  # repeat: ignored
                judgement("J9", "strong fit"),  # unknown: ignored
            ]
        ),
    )
    assert [(r.candidate.uid, r.label) for r in recs] == [("g:1", "fit")]
    assert [c.uid for c in unjudged] == ["g:2"]


def test_empty_shortlist_never_calls_the_llm():
    def must_not_call(system, prompt):
        raise AssertionError("LLM called for an empty shortlist")

    assert judge_shortlist(Preferences(), [], must_not_call) == ([], [])


def test_places_in_words_explains_remote_or_city():
    from matching.judge import places_in_words

    prefs = Preferences(locations=["Bengaluru", "Hyderabad"], workplace_types=["remote"])
    assert (
        places_in_words(prefs)
        == "Any role in Bengaluru, Hyderabad, or a remote role open to India."
    )
    assert places_in_words(Preferences()) == "Any location."


def test_prompt_tells_model_places_were_already_checked():
    prefs = Preferences(
        target_roles=["backend"], locations=["Bengaluru"], workplace_types=["remote"]
    )
    prompt = build_prompt(prefs, [job(1)])
    assert "Accepted places: Any role in Bengaluru, or a remote role open to India." in prompt
    assert '"workplace_types"' not in prompt  # the raw list is what confused the model
