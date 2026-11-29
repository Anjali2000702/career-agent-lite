# Career Agent Lite

An AI career agent: tell it what you want, it finds jobs that fit **and says why**, and it
tailors your resume to a job **without inventing anything**.

> Live demo: **(add Vercel link)** · API docs: **(add Render link)/docs**
> Demo data uses fictional resumes. There is no login, so never upload a real resume to the demo.

## What it does
1. **Preference memory**: chat in plain words ("ML or backend roles, Bengaluru or remote,
   no crypto"). An LLM turns each message into structured preferences and dealbreakers,
   updating, not overwriting, what it remembers.
2. **Matching with reasons**: hybrid search (pgvector embeddings + Postgres full-text),
   explainable rules (dealbreakers, location aliases, remote-open-to-India, seniority),
   rank fusion, per-company diversity, then an LLM labels the shortlist
   *strong fit / fit / stretch* with a reason and what to check.
3. **Ghost and duplicate detection**: duplicate postings hidden; stale (180+ days, set from
   the data's age distribution), mass-posted, reposted and vague listings flagged.
4. **Grounded resume tailoring**: the LLM may reword and reorder; deterministic code rejects
   any new number, tool or skill not already in the resume, and lists what it rejected.
   Download as **PDF or Word**; the server re-checks the content before building the file.
5. **PDF resume import**, with every imported line verified against the PDF text.

## Architecture
```mermaid
flowchart LR
  GH[Greenhouse / Lever APIs] -->|nightly GitHub Action| ING[ingest + embed + flag]
  ING --> DB[(Neon Postgres + pgvector)]
  UI[React on Vercel] -->|REST| API[FastAPI on Render]
  API --> DB
  API --> GEM[Gemini: embeddings + structured output]
```

## Stack
Python 3.13 · FastAPI · PostgreSQL 18 + pgvector (Neon) · Gemini API · React 19 + Vite ·
pytest + ruff · Docker · GitHub Actions CI/CD · Render · Vercel. All on free tiers.

## Engineering notes
- **CI on every push**: lint, format check, 140+ tests (including database tests against a
  pgvector service container), frontend build, Docker build + smoke test. Render deploys
  only when every check passes.
- **Bugs found and fixed** (details in `docs/BUILD_LOG.md`): idle DB transaction during slow
  LLM calls, HNSW `ef_search` silently capping results at 40, remote jobs limited to other
  countries slipping through, PDF text losing spaces around bold words, a spoofable
  `X-Forwarded-For` rate-limit key.

## Run locally
```bash
# backend (from backend/)
python -m venv ../career-agent-env && ../career-agent-env/Scripts/activate   # Windows
pip install -r requirements-dev.txt
cp .env.example .env        # fill in DATABASE_URL and GEMINI_API_KEY
python -m db.init_db
python -m pipeline.daily    # fetch, embed, flag jobs
uvicorn api.main:app --reload

# frontend (from frontend/)
npm ci && cp .env.example .env.local && npm run dev
```

## Docs
- `docs/BUILD_LOG.md`: every step, decision and incident
- `docs/HOW_IT_WORKS.md`: the pipeline in brief
- `docs/FRONTEND.md`: React app structure
- `docs/DEPLOY.md`: deployment guide

## Limitations
No authentication (demo only); flat preference schema (no conditional rules); the
grounding check can't catch an invented claim that adds no new tool or number, which is why
every change is shown for review before download.
