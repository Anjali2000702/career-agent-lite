# Build log: how Career Agent Lite was built, step by step

> **Folder layout:** Python code lives in `backend/` (run every `python -m ...`, `pytest` and `uvicorn` command from inside `backend/`), the React app in `frontend/`.

Written so I can explain every decision in an interview. Each step: **what**, **how**,
**why this way**, and **questions an interviewer may ask**.

Stack: Python 3.13, PostgreSQL 18 + pgvector on Neon (free), Gemini API (free tier),
FastAPI, pytest, ruff, GitHub Actions. Target deployment: Render (API, Docker),
Vercel (React frontend).

---

## Step 1. Project setup
**What:** virtual environment, `.gitignore`, `.gitattributes`, `.env.example`, GitHub repo.

**How:**
- `python -m venv career-agent-env`: a private Python per project so library versions
  never clash between projects.
- `.gitignore`: venv, `.env` (secrets), caches, `data/raw/`, `data/private/` (my resume).
  A `#` comment only works at the start of a line in `.gitignore`.
- `.gitattributes`: store text with LF endings. Windows uses CRLF; Linux servers
  (Docker, CI, Render) expect LF. Prevents "bad interpreter ^M" errors.
- `.env.example` is committed with fake values; the real `.env` never is.

**Incident:** a real API key was typed into `.env.example`. GitHub push protection
blocked the push. Fixed with `git commit --amend` (the commit was never pushed, so
rewriting it was safe), verified with `git show HEAD:.env.example`.

**Q: Why amend instead of a new commit?** A new commit leaves the key in history, and
GitHub receives every commit. Only amend commits that haven't been pushed.

---

## Step 2. Fetching jobs (`ingestion/`)
**What:** pull jobs from the Greenhouse and Lever public job-board APIs.

**How:**
- One shared `Job` pydantic model. Each source has `fetch_raw_jobs -> to_job -> fetch_jobs`.
- Greenhouse: `boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true`. HTML in
  `content` is double-escaped, so `html_to_text` unescapes, strips tags, unescapes again.
- Lever: `api.lever.co/v0/postings/{board}?mode=json`. Dates are milliseconds since 1970
  (divide by 1000). The description is split into intro + titled lists + closing text.
- `uid = "source:id"` because two sites can reuse the same id.
- Error handling by level:
  - 404 -> warning + empty list (wrong board name)
  - other HTTP errors -> raise loudly (don't silently save "0 jobs")
  - one malformed job -> skip just that job
  - one failing company in the runner -> log it and continue with the rest
- The HTTP client is passed in (dependency injection) so tests can use a fake transport.

**Why not scrape LinkedIn/Naukri?** Against their terms, brittle, and a bad look for a
company whose product depends on job data.

**Q: How do you test code that calls the internet?** `httpx.MockTransport`: the real
code runs, but with fake responses. No network, fully deterministic.

---

## Step 3. Company list and tech filter
- `companies.toml`: the company list is data, not code. Python reads it with the
  built-in `tomllib`.
- Probed ~50 companies for board existence and India/remote coverage. Chose 17, giving
  ~1,335 tech jobs (sized to the Gemini embedding quota).
- `is_tech_role`: include regex (engineer, ML, data scientist...) AND NOT exclude regex
  (sales, account executive, legal, collection...). `\bai\b` uses word boundaries so
  "Email" doesn't count as "AI".

**Q: The filter makes mistakes. Why is that OK?** It's a cheap first pass to save quota;
the LLM judge decides relevance later. Cheap rules first, expensive AI on what's left.

---

## Step 4. Tests and CI
- pytest for tests, ruff for lint + format checks.
- `.github/workflows/ci.yml`: on every push/PR, a fresh Ubuntu machine installs Python
  3.13 and runs ruff and pytest. Red = broken. Later: deploy only on green.
- A `services:` Postgres+pgvector container (same versions as Neon) lets database tests
  run in CI. Locally they're skipped unless `TEST_DATABASE_URL` is set. DB tests refuse
  to run against Neon, because they drop tables.

---

## Step 5. Database (`db/`)
- Neon free Postgres: doesn't expire (Render's free DB is deleted after 30 days).
  Singapore region, next to Render Singapore.
- `jobs` table highlights:
  - `uid` primary key, so the database itself refuses duplicates
  - `first_seen_at` / `last_seen_at`, `is_active`
  - `content_hash` (SHA-256 of title + description)
  - `embedding vector(768)` with an HNSW index
  - `search_tsv`: a generated column (title weight A, description weight B) with a GIN index
- **Upsert** (`INSERT ... ON CONFLICT DO UPDATE`): a second run updates and never
  duplicates; `first_seen_at` is never overwritten.
- **Embedding rule in SQL:** keep the old embedding if `content_hash` is unchanged,
  otherwise set it to NULL, so only changed jobs are re-embedded (protects free quota).
- `deactivate_missing` runs only for companies fetched successfully. An API outage must
  not "close" all of a company's jobs.
- Upsert + deactivate happen in one transaction (one commit).
- Query parameters (`%(name)s`), never string formatting, so no SQL injection.

---

## Step 6. Embeddings (`embeddings/`)
- `gemini-embedding-001`, shortened to 768 dimensions, normalized by us (Gemini only
  normalizes the full 3,072-dimension output).
- `task_type`: `RETRIEVAL_DOCUMENT` for jobs, `RETRIEVAL_QUERY` for user preferences.
- Job text: key facts first, description trimmed to 2,000 chars at a word boundary.
- `TokenBudget` paces requests under the tokens-per-minute limit.
- `call_with_retries`: retries 429 (waits 60s) and 5xx (exponential backoff); never
  retries 400/401/403; stops immediately on a *daily* quota error (`PerDay` in the error).
- Commits after each batch, so it's resumable. The free tier allowed ~1,000 texts/day,
  so 1,335 jobs took two days.
- `zip(..., strict=True)`, so a short reply can never attach vectors to the wrong jobs.

**Incident:** `IdleInTransactionSessionTimeout`. The SELECT opened a transaction that
stayed open during pacing and 5 minutes of retries, and Neon killed the connection.
Fix: commit right after reading, before any slow call. A regression test asserts the
connection is IDLE during every API call.

**Finding:** the 8 nearest neighbours of a Pinterest ML job were all Pinterest jobs
(shared boilerplate text). Fixed at ranking time with diversification instead of
re-embedding everything.

---

## Step 7. Preference memory (`memory/`)
- `Preferences` pydantic model: roles, seniority (Literal), locations, workplace types
  (Literal), skills, interests, dealbreakers (kind/value/reason), summary.
- Each message: current preferences JSON + new message -> Gemini **structured output**
  (`response_schema`) -> pydantic validation -> `clean_preferences` (plain rules:
  dedupe, strip) -> stored as JSONB in `users`.
- Prompt rules: keep unless changed, record only stated facts, dealbreakers need
  explicit negative words, retractions update.
- The model is a setting (`GEMINI_TEXT_MODEL`), chosen from `python -m llm.list_models`.

**Known limits:** the flat schema can't express conditional preferences ("on-site only
in Gurugram"), and the model once inferred "hybrid" on its own. The change list shown
after every message lets the user see and correct this.

---

## Step 8. Matching (`matching/`)
Search -> rules -> fuse -> diversify -> judge.

- **Hybrid search, one SQL query, two CTEs:** pgvector cosine (`<=>`) top 200 +
  full-text `ts_rank` top 200 with `to_tsquery('ml | backend | llms')`. Generic words
  are dropped, and user text is reduced to letters/digits so it can't break query syntax.
- **HNSW pitfall:** when the index is used, Postgres returns at most `hnsw.ef_search`
  rows (default 40), without any error. Measured: asked for 200, got 40.
  Fix: `SET hnsw.ef_search` to the pool size.
- **Rules in plain code**, each exclusion with a reason:
  - dealbreakers (whole-word keyword match in title + description)
  - location aliases (Gurgaon = Gurugram)
  - remote jobs must be open to India (only filler words like "remote" may remain
    in the location)
  - too-senior titles for intern searches
  - likely ghost listings (Step 11)
- **Reciprocal Rank Fusion:** score = sum of 1/(60 + rank). Ranks, not raw scores,
  because cosine distance and `ts_rank` are on different scales.
- **Diversify:** at most 2 per company; top up if there are few companies.

**Incidents:** "New York, NY, Toronto" passed as remote (city names aren't countries),
and "Remote or Bengaluru" excluded on-site Bengaluru jobs. Both fixed, with tests built
from those exact real locations.

---

## Step 9. LLM judge (`matching/judge.py`)
- Only the top 20 go to the LLM: one call per search, not thousands.
- `key_parts`: first 500 chars + 900 chars from the requirements heading, because fit is
  decided by requirements, which are often far down the posting.
- Labels: strong fit / fit / stretch / not a fit, plus a reason citing job facts and a
  "to check" note.
- Short ids J1..J20 (easy for the model to copy correctly). Output is validated:
  unknown and repeated ids ignored, skipped jobs reported, and an empty shortlist never
  calls the LLM.
- Places are spelled out in words ("Any role in Bengaluru, or a remote role open to
  India") because the raw lists made the model penalise on-site roles.

---

## Step 10. Resume tailoring with a grounding check (`tailoring/`)
- Resume as simple markdown (skills + numbered bullets B1..Bn). Private, never
  committed; in production it's stored in `users.resume_md`.
- The LLM may reword and reorder. It returns a headline, a skill order and edited bullets.
- **The grounding check is plain code.** It rejects:
  - new or changed numbers
  - tool-like words the resume never mentions, whether copied from the job or invented
    (internal capitals like PyTorch, all-caps like AWS, symbols like C++, capitalised
    uncommon words like Kubernetes)
  - skills that aren't in the resume's skills list
- Rejections are shown with reasons, and nothing rejected is used.
- Common words that postings capitalise ("Engineer") are not treated as tools.

**Incident (caught by a test):** the first version only caught tools copied *from the
job posting*. A fake LLM that invented "PyTorch" (not in the job) slipped through.
Fixed: any tool-like word the resume never mentions is rejected, whatever its source.

**Q: Why not use an LLM to check the LLM?** It can make the same mistake. A word
comparison is predictable and unit-tested.
**Limit:** an invented claim with no new tool or number ("led a team") can pass. The
side-by-side review page is the safeguard: the user approves before anything is sent.

---

## Step 11. Duplicate and ghost-job flags (`cleaning/`)
- **Duplicates:** key = company + normalized title + normalized location. The newest
  posting is kept; the others get `duplicate_of`; search skips duplicates.
- **Ghost signals:**
  - `stale`: open more than 180 days (board date, or when we first saw it). Chosen from
    the data: median age 71 days, p75 171, p90 432. 60 days flagged 54% of jobs, so the
    warning meant nothing; 180 flags roughly the oldest quarter.
  - `mass_posted`: 3+ identical postings at once
  - `reposted`: the same key closed and reappeared within 120 days
  - `vague`: description under 600 characters
- One signal = a warning on the card. Two or more = set aside as "likely ghost listing",
  with the reasons. Never silently deleted.
- Pure functions + one repository module. Recomputed by `python -m cleaning.run` and by
  the daily pipeline.

**Q: How did you pick 180 days?** From the age distribution of our own data, not a guess.
A warning on half of all jobs gets ignored; it has to be rare to be useful.

---

## Step 12. API (`api/`)
- App factory `create_app(pool, services, limiter)`. Tests inject a test-database pool
  and fake Gemini services.
- Endpoints (docs auto-generated at `/docs`):
  - `GET /health`
  - `GET /users/{id}/preferences`
  - `POST /users/{id}/chat`
  - `PUT /users/{id}/resume`
  - `GET /users/{id}/recommendations`
  - `POST /users/{id}/tailor`
  - `GET /jobs/{uid}`
- `psycopg_pool.ConnectionPool`: 1-5 connections; `check_connection` replaces
  connections Neon closed while idle; `register_vector` on each new connection.
- **Pattern for LLM routes:** borrow a connection -> read -> give it back -> call Gemini
  holding no connection -> borrow again to save. Keeps the small pool free and avoids
  idle transactions.
- Recommendations are cached per user for 12 hours, keyed by a hash of the preferences.
  A reload costs no Gemini quota.
- Rate limit: 10 expensive calls per minute per client IP (`X-Forwarded-For` behind
  Render's proxy). It's in-memory, so per process; many instances would need Redis.
- Errors: daily quota -> 503 with a clear message; invalid model output -> 502;
  unknown user/job -> 404; resume without bullets -> 422.
- `/health` never touches the database. Render polls it every few seconds, and a query
  each time would keep Neon awake and burn its free compute hours.
- Routes are plain `def`, not `async def`: FastAPI runs them in a thread pool, which suits
  the synchronous psycopg and Gemini clients.
- No login (the user id is in the URL): fine for a demo, stated as a limitation.

---

## Step 13. Daily pipeline (`pipeline/daily.py`)
Fetch -> save/deactivate -> embed new or changed jobs -> recompute flags. Every stage is
idempotent (safe to re-run), so a failed night catches up the next night. It will be
scheduled with GitHub Actions at deploy time.

## Step 14. React frontend (`frontend/`)
Vite + React 19, plain CSS, four screens (chat, resume, matches, tailor). Shared state
(user id, tab, selected job) lives in `App.jsx`; each screen keeps its own local state.
All backend calls go through `src/api.js`. Built in CI on every push. Full details in
`docs/FRONTEND.md`.

## Step 15. PDF resume upload (`tailoring/pdf_import.py`, `POST /users/{id}/resume/pdf`)
- **Extract** text with `pypdf` (pure Python). Reject: not a PDF (checks the `%PDF`
  header, not the file name), over 2 MB, over 5 pages, almost no text (scanned image).
- **Organize** with the LLM into skills + sections + bullets (structured output,
  temperature 0). Prompt: copy bullets word for word; only repair PDF artifacts; leave
  out contact details, name and education (not needed; don't store what you don't use).
- **Verify** every bullet with plain code: the bullet's letters and digits (all spaces
  and symbols removed, hyphenated line breaks rejoined) must appear in the PDF's letters.
  - First version compared *words* and falsely flagged 2 of 9 real bullets: PDFs drop
    spaces around bold text ("anXGBoost classifierachieving0.979").
  - Letters-only fixed that. On the real resume: 9/9 real bullets pass; an invented
    bullet and a single changed digit (0.979 -> 0.99) are both flagged.
- **Not saved automatically**: the result fills the text box with any unverified bullets
  listed; the user reviews, edits and saves with `PUT /resume`.
- Tests build a small PDF in code (no personal file in the repo).

**Q: Why verify the import at all?** The imported resume is the source of truth that the
tailoring grounding check compares against. If the import silently changed a claim,
every later check would trust the wrong text.

## Step 16. Download the tailored resume as PDF or Word (`tailoring/document.py`)
- `POST /users/{id}/tailor/document` with `format: "pdf" | "docx"`.
- **No second AI call.** The browser sends back exactly what the user reviewed (headline,
  skill order, accepted edits); calling the LLM again could produce different text from
  what was approved.
- **The server re-runs the grounding check** on that request. The browser is never
  trusted: a hand-edited request adding "Kubernetes" or "PyTorch" is dropped. A test
  sends exactly such a tampered request and checks neither word is in the file.
- Document = original resume + accepted edits. Skills keep their resume categories;
  items and categories are ordered by relevance to the job.
- Single column, standard fonts, real selectable text: what applicant tracking systems
  parse best. PDF via `reportlab`, Word via `python-docx`; both built in memory (BytesIO)
  and returned with `Content-Disposition: attachment`.
- Name, contact line and Education come from optional `# Name` / contact / `## Education`
  lines in the resume text. The PDF import still leaves contact details out (privacy);
  the user adds them only if they want them in the downloaded file.
- Checked visually by rendering a sample: fixed a duplicate "Education" label under the
  EDUCATION heading.

## Step 17. Import name, contact and education from the PDF
- First version left them out (privacy), so downloaded resumes had no name or education.
  Bad UX: users shouldn't retype what's already in their PDF. Now the import reads the
  name, each contact item and one line per degree.
- **Verification by parts** for these details: split at `|` `,` `;` and check each piece.
  Tested on a real resume: education spread over two PDF lines got reordered when
  joined, so a whole-line check falsely flagged it; the parts check passes it, and a
  changed CGPA (7.91 -> 8.91) is still flagged. Bullets keep the strict whole-line check.
- Education is shown right after the contact line, before skills (usual student order).
- **Privacy note:** the demo has no login; the user id in the URL is the only key. Anyone
  who knows a user id could download that person's tailored resume with contact details.
  For the public demo, use fictional test resumes; real use needs authentication.

## Step 18. Repository layout: `backend/` and `frontend/`
- One folder per deployable part: Render builds `backend/` (Docker), Vercel builds
  `frontend/`. `.github/workflows/` stays at the root because GitHub only looks there.
- Moved with `git mv`, so GitHub shows renames and `git log --follow` keeps history.
- No import changes: commands run from inside `backend/`, so `from db.connection ...`
  still resolves. CI uses `working-directory: backend`.
- Considered wrapping everything in one package (`backend/app/...`): common in larger
  projects, but it would change imports in ~40 files for no benefit at this size.

## Step 19. Deployment and CD
- **Dockerfile** (`backend/`): `python:3.13-slim`; dependencies installed before copying
  code (layer caching: code-only changes rebuild in seconds); non-root user; listens on
  Render's `$PORT`. `.dockerignore` keeps `.env`, `data/`, tests and caches out of the image.
- **CI `docker` job**: builds the image and starts it with dummy settings, then polls
  `/health`. Works without a database because the pool connects in the background and
  `/health` never queries it.
- **CD**: Render's Auto-Deploy = *After CI Checks Pass*: Render deploys only if every
  GitHub check on the commit passes (and never if no checks are found). No deploy-hook
  scripting needed.
- **Nightly refresh**: `.github/workflows/daily.yml`, cron 20:30 UTC (02:00 IST) plus a
  manual "Run workflow" button; secrets from GitHub Actions secrets; 60-minute timeout.
- **Security fix found while preparing deployment**: the rate limiter used the FIRST
  `X-Forwarded-For` address, which the client controls; a new fake IP per request would
  bypass the limit. Now it uses the LAST address, the one appended by Render's proxy.
- Steps for Render, Vercel, CORS and secrets: `docs/DEPLOY.md`.

## Step 20. Full code review before deploying
Read every file line by line, looking for production problems that tests don't cover.
Each fix has a new test.

| Problem | Why it matters | Fix |
|---|---|---|
| Any pydantic `ValidationError` became "the AI returned an invalid answer" (502) | Our own bugs, e.g. an old-format cache entry, were disguised; that user got 502 for 12 hours | Gemini wrapper raises its own `ModelOutputError` (also for empty/blocked replies); only that maps to 502. Old cache entries are treated as a miss |
| Web requests used batch retry settings: 6 tries x 60 s | A rate limit froze the page for ~5 minutes | `call_with_retries(attempts, max_wait)`: web requests get 2 tries, 5 s max, then a clear 503 |
| Recommendations held a DB connection during the embedding API call | Breaks our own "no connection during slow calls" rule; blocks the small pool | Embed first, then borrow the connection |
| `SET hnsw.ef_search` on a pooled connection | Setting leaks to whoever borrows the connection next | `SET LOCAL`: lasts only for the current transaction |
| Rate limiter remembered every IP forever | Memory grows without limit | Sweep clients with no calls in the window when the table gets large (first attempt only cleaned the current IP; a test caught it) |
| Damaged/encrypted PDFs could raise unexpected errors | 500 instead of a clear message | Any reading error -> "could not be read. Damaged or password-protected?" |
| Download request had no size limits on edits/skills | Large bodies could waste server work | `max_length` on every field |
| Resume bullets pasted from Word (`•`, `*`) rejected | "No bullets found" for normal resumes | Accept `-`, `*`, `•` |
| Frontend removed a screen when switching tabs | Lost unsaved resume text, chat history, tailored results (and re-tailoring costs a Gemini call) | Screens stay mounted once opened (hidden). Matches searches again only when preferences changed, not on every tab switch, because each search uses rate-limit budget |

Noted, not changed: the requirements finder also matches "experience"/"skills" in body
text (only affects which excerpt the judge sees); job descriptions are given to the LLM as
data and could contain instructions (prompt injection), so the judge's output is validated
and only affects labels, never actions.

---

## Numbers to remember
- 17 companies, ~5,000 postings fetched, ~1,335 tech roles kept.
- 768-dimension embeddings; ~1,000 embeddings/day on the free quota; resumable.
- Search pool 200 + 200, shortlist 20, show up to 5.
- 148 automated tests (with database), a frontend build and a Docker build + smoke test, all in CI.
