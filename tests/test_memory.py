from memory.extract import (
    SYSTEM_PROMPT,
    build_prompt,
    clean_preferences,
    describe_changes,
    update_preferences,
)
from memory.models import Dealbreaker, Preferences


def test_clean_removes_blanks_and_case_insensitive_duplicates():
    messy = Preferences(
        target_roles=["Backend Engineer", " backend engineer ", ""],
        locations=["Bengaluru", "bengaluru", "Pune"],
        workplace_types=["remote", "remote"],
        dealbreakers=[
            Dealbreaker(kind="keyword", value="fintech", reason="no fintech"),
            Dealbreaker(kind="keyword", value=" Fintech ", reason="repeat"),
        ],
        summary="  Backend roles.  ",
    )
    clean = clean_preferences(messy)
    assert clean.target_roles == ["Backend Engineer"]
    assert clean.locations == ["Bengaluru", "Pune"]
    assert clean.workplace_types == ["remote"]
    assert [d.value for d in clean.dealbreakers] == ["fintech"]
    assert clean.summary == "Backend roles."


def test_update_sends_current_preferences_and_message_to_the_llm():
    current = Preferences(locations=["Bengaluru"], summary="Roles in Bengaluru.")
    seen = {}

    def fake_generate(system, prompt):
        seen["system"], seen["prompt"] = system, prompt
        return Preferences(locations=["Bengaluru", "Pune", "pune"], summary="Bengaluru or Pune.")

    updated = update_preferences(current, "  actually Pune is fine too ", fake_generate)

    assert seen["system"] == SYSTEM_PROMPT
    assert '"Bengaluru"' in seen["prompt"]  # the model sees what we already know
    assert seen["prompt"].endswith("actually Pune is fine too")
    assert updated.locations == ["Bengaluru", "Pune"]  # cleaned after the LLM


def test_prompt_contains_current_json_then_message():
    prompt = build_prompt(Preferences(skills=["Python"]), "I like LLM work")
    assert prompt.index("CURRENT preferences") < prompt.index("NEW MESSAGE")
    assert '"Python"' in prompt


def test_describe_changes_lists_additions_and_removals():
    old = Preferences(
        locations=["Bengaluru", "Mumbai"],
        dealbreakers=[Dealbreaker(kind="keyword", value="crypto", reason="no crypto")],
    )
    new = Preferences(
        locations=["Bengaluru", "Pune"],
        dealbreakers=[Dealbreaker(kind="keyword", value="fintech", reason="no fintech")],
    )
    assert describe_changes(old, new) == [
        "+ locations: Pune",
        "- locations: Mumbai",
        "+ dealbreakers: fintech (no fintech)",
        "- dealbreakers: crypto",
    ]


def test_describe_changes_ignores_summary_only_edits():
    assert describe_changes(Preferences(summary="a"), Preferences(summary="b")) == []
