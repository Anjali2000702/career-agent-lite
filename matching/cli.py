"""Find matching jobs for a user's saved preferences.

Run with:  python -m matching.cli --user anjali
"""

import argparse
import logging

from db.connection import get_connection
from db.users_repo import load_preferences
from embeddings.gemini import embed_texts, get_client
from matching.pipeline import find_matches


def main() -> None:
    parser = argparse.ArgumentParser(description="Show the job shortlist for a user.")
    parser.add_argument("--user", default="demo")
    parser.add_argument("--top", type=int, default=20)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    client = get_client()

    def embed_query(text: str) -> list[float]:
        return embed_texts(client, [text], task_type="RETRIEVAL_QUERY")[0]

    with get_connection() as connection:
        prefs = load_preferences(connection, args.user)
        if not prefs.summary:
            print(f"No preferences saved for '{args.user}'. Run memory.chat first.")
            return
        result = find_matches(connection, prefs, embed_query, shortlist_size=args.top)

    print(f"Looking for: {prefs.summary}\n")
    print(f"Searched {result.searched} candidate jobs, set aside {len(result.excluded)}:")
    for reason, count in result.exclusion_summary():
        print(f"  {count:4}  {reason}")

    print(f"\nShortlist ({len(result.shortlist)} jobs):")
    for n, job in enumerate(result.shortlist, start=1):
        sem = f"sem #{job.vector_rank}" if job.vector_rank else "sem -"
        kw = f"kw #{job.keyword_rank}" if job.keyword_rank else "kw -"
        print(f"{n:3}. {job.title} | {job.company} | {job.location}  [{sem}, {kw}]")


if __name__ == "__main__":
    main()
