"""Morning-style recommendations: a few jobs that fit, each with a reason.

Run with:  python -m matching.recommend --user demo
"""

import argparse
import logging
from collections import Counter

from db.connection import get_connection
from db.users_repo import load_preferences
from embeddings.gemini import embed_texts, get_client
from llm.gemini_text import generate_structured
from matching.judge import Judgements, judge_shortlist
from matching.pipeline import find_matches

SHOW_LABELS = ("strong fit", "fit", "stretch")


def main() -> None:
    parser = argparse.ArgumentParser(description="Recommend jobs with reasons.")
    parser.add_argument("--user", default="demo")
    parser.add_argument("--max", type=int, default=5, help="how many recommendations to show")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    client = get_client()

    def embed_query(text: str) -> list[float]:
        return embed_texts(client, [text], task_type="RETRIEVAL_QUERY")[0]

    def generate(system: str, prompt: str) -> Judgements:
        return generate_structured(client, system, prompt, Judgements, temperature=0.1)

    with get_connection() as connection:
        prefs = load_preferences(connection, args.user)
        if not prefs.summary:
            print(f"No preferences saved for '{args.user}'. Run memory.chat first.")
            return
        result = find_matches(connection, prefs, embed_query)

    recommendations, unjudged = judge_shortlist(prefs, result.shortlist, generate)
    counts = Counter(r.label for r in recommendations)
    picks = [r for r in recommendations if r.label in SHOW_LABELS][: args.max]

    print(f"Looking for: {prefs.summary}\n")
    print(
        f"Searched {result.searched} jobs, set aside {len(result.excluded)} by your rules, "
        f"judged {len(recommendations)}: "
        + ", ".join(f"{counts[label]} {label}" for label in (*SHOW_LABELS, "not a fit"))
    )
    if not picks:
        print("\nNo good matches today. That happens; better none than a bad one.")
    for n, rec in enumerate(picks, start=1):
        job = rec.candidate
        print(f"\n{n}. [{rec.label.upper()}] {job.title}")
        print(f"   {job.company} | {job.location} | {job.workplace_type or 'workplace not stated'}")
        print(f"   Why: {rec.reason}")
        print(f"   Check: {rec.to_check}")
        for warning in job.warnings:
            print(f"   Warning: {warning}")
        print(f"   {job.url}")
        print(f"   id: {job.uid}   (tailor your resume: python -m tailoring.cli --job {job.uid})")
    if unjudged:
        print(f"\n({len(unjudged)} shortlisted jobs were not judged by the model and are hidden.)")


if __name__ == "__main__":
    main()
