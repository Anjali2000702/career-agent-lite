"""Tailor your resume to one job and save a review page.

Run with:  python -m tailoring.cli --job greenhouse:8258587
           (job ids are printed by: python -m matching.recommend --user <you>)
"""

import argparse
from pathlib import Path

from db.connection import get_connection
from embeddings.gemini import get_client
from llm.gemini_text import generate_structured
from matching.judge import key_parts
from tailoring.resume import parse_resume
from tailoring.tailor import TailoredDraft, tailor_resume, to_markdown

RESUME_FILE = Path("data/private/resume.md")
OUTPUT_DIR = Path("data/private/tailored")


def main() -> None:
    parser = argparse.ArgumentParser(description="Tailor your resume to one job.")
    parser.add_argument(
        "--job", required=True, help="job id, e.g. greenhouse:8258587 (or just 8258587)"
    )
    parser.add_argument("--resume", type=Path, default=RESUME_FILE)
    args = parser.parse_args()

    resume = parse_resume(args.resume.read_text(encoding="utf-8"))
    job_id = args.job.strip()
    with get_connection(register_vectors=False) as connection:
        # Accept the full id ("greenhouse:8775507002") or just the number part.
        rows = connection.execute(
            "SELECT uid, title, company, description FROM jobs WHERE uid = %s OR source_id = %s",
            (job_id, job_id),
        ).fetchall()
    if not rows:
        print(f"No job with id '{job_id}'. Copy the id shown by matching.recommend,")
        print("e.g. greenhouse:8258587 or lever:9ae5ca62-3b5f-4bc4-9986-5c475f597223")
        return
    if len(rows) > 1:
        print(f"'{job_id}' matches several jobs; use the full id: {[r[0] for r in rows]}")
        return
    uid, title, company, description = rows[0]

    client = get_client()

    def generate(system: str, prompt: str) -> TailoredDraft:
        return generate_structured(client, system, prompt, TailoredDraft, temperature=0.2)

    job_text = key_parts(description)
    result = tailor_resume(resume, title, company, job_text, generate)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_file = OUTPUT_DIR / f"{uid.replace(':', '_')}.md"
    out_file.write_text(to_markdown(result, title, company), encoding="utf-8")

    accepted = len(result.edits) - len(result.rejected_edits)
    print(f"Tailored for: {title} at {company}")
    print(f"Bullet edits: {accepted} accepted, {len(result.rejected_edits)} rejected by grounding")
    print(f"Skills: {len(result.skills)} kept, {len(result.rejected_skills)} rejected")
    for edit in result.rejected_edits:
        print(f"  rejected {edit.bullet_id}: {'; '.join(edit.problems)}")
    for skill in result.rejected_skills:
        print(f"  rejected skill: {skill}")
    print(f"\nReview page: {out_file}")


if __name__ == "__main__":
    main()
