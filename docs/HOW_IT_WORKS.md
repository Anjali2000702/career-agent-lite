# How Career Agent Lite works (study notes for interviews)

> **Folder layout:** Python code lives in `backend/` (run every `python -m ...`, `pytest` and `uvicorn` command from inside `backend/`), the React app in `frontend/`.

## Pipeline
1. **Ingestion** (`ingestion/`): Greenhouse + Lever public APIs -> one `Job` format ->
   tech-role filter -> upsert into Postgres. Jobs no longer listed become inactive
   (only for companies fetched successfully, so an API outage never "closes" jobs).
2. **Embeddings** (`embeddings/`): title + key facts + first 2,000 chars of each job ->
   `gemini-embedding-001` at 768 dims, normalized (Gemini only normalizes full 3,072).
   Paced under the per-minute token limit, stops on the daily quota, commits per batch,
   so it is resumable. Re-embeds only jobs whose text changed (content hash).
3. **Preference memory** (`memory/`): each chat message + current preferences -> LLM ->
   structured JSON (pydantic schema) -> cleaned by plain rules -> stored as JSONB.
   Updates, not overwrites; retractions remove things; only stated facts are recorded.
4. **Matching** (`matching/`): search -> rules -> fuse -> diversify -> judge.
   - Hybrid search: pgvector cosine (meaning) + Postgres full-text (exact terms).
   - Rules in plain code: dealbreakers, location aliases, remote-open-to-India,
     too-senior for intern searches. Every exclusion has a reason shown to the user.
   - Reciprocal Rank Fusion: 1/(60+rank) per search; ranks, not raw scores, because
     the two scores are on different scales.
   - Diversify: max 2 per company (fixes one company's boilerplate dominating).
   - LLM judge on the top 20 only: strong fit / fit / stretch / not a fit, a reason
     citing job facts, and what to check. Output validated: unknown/repeated ids ignored,
     skipped jobs reported.
5. **Resume tailoring** (`tailoring/`): see below.

## Resume tailoring and the grounding check (the key design decision)
The LLM may reword and reorder. It may never add a skill, tool, number or claim.

- The LLM gets numbered bullets (B1, B2...) and the job's key parts, and returns only
  the bullets worth changing, a skills order and a headline (structured output).
- **Grounding check (`tailoring/grounding.py`) is plain code, not another LLM**:
  - *New numbers*: any number in the rewrite that isn't in the original bullet.
  - *Added tools*: skill-like words in the rewrite (internal capitals like PyTorch,
    all-caps like AWS, symbols like C++, or capitalised non-common words like
    Kubernetes) that the resume never mentions, whether copied from the job or
    invented by the model.
  - *Skills*: each tailored skill must already exist in the resume's skills.
- Anything failing is **not used** and is listed with the reason on the review page.
- Why code, not an LLM checker: a second LLM can make the same mistake. A rule that
  compares words is predictable and testable.
- Known limits: a paraphrase that invents a claim without new tools or numbers
  (e.g. "led a team") can pass. Mitigation: the review page shows every change
  side by side, and the user approves before anything is sent (as Elip does).

## Bugs found and fixed (good interview stories)
- **Open DB transaction during slow API calls** -> Neon killed the connection.
  Fix: end the read transaction before waiting/calling Gemini. Regression test checks
  the connection is idle during every API call.
- **HNSW returns at most `ef_search` rows (default 40), silently.** Measured: asked
  for 200, got 40. Fix: `SET hnsw.ef_search` to the pool size.
- **"Remote" jobs limited to other countries** ("Remote - Toronto") slipped through.
  Fix: a remote job counts only if nothing but filler words remains after removing
  "remote", or it names India/APAC/worldwide.
- **"Remote or Bengaluru" excluded on-site Bengaluru jobs**, first in the rules, then
  in the LLM judge. Fix: locations + remote means "any role there, or remote"; the judge
  gets this spelled out in words instead of raw lists.
- **Embeddings clustered by company** (8/8 nearest neighbours were Pinterest) because of
  shared boilerplate. Fix at ranking time with diversification instead of re-embedding.
