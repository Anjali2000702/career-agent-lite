"""The API endpoints.

Pattern in every route that calls Gemini:
  1. borrow a DB connection, read what's needed, give the connection back
  2. call Gemini (slow) while holding NO connection and NO open transaction
  3. borrow a connection again to save the result
This keeps the small pool free for other requests and avoids idle transactions,
the bug Neon caught earlier in the embedding loop.
"""

from collections import Counter
from datetime import UTC, datetime
from typing import Annotated

import pydantic
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, UploadFile
from fastapi.responses import RedirectResponse, Response
from psycopg_pool import ConnectionPool

from api.ratelimit import client_key
from api.schemas import (
    ChatIn,
    ChatOut,
    DocumentIn,
    EditOut,
    JobOut,
    Pick,
    PreferencesOut,
    RecommendationsOut,
    ResumeImportOut,
    ResumeIn,
    ResumeOut,
    SetAside,
    TailorIn,
    TailorOut,
)
from api.services import Services
from cleaning.flags import describe_flag
from db.cache_repo import load_cached, save_cached
from db.users_repo import load_preferences, load_resume, save_preferences, save_resume
from matching.judge import Judgements, judge_shortlist, key_parts
from matching.models import Candidate
from matching.pipeline import find_matches
from matching.retrieve import build_query_text
from memory.extract import describe_changes, update_preferences
from memory.models import Preferences
from tailoring.document import build_document, render_docx, render_pdf
from tailoring.pdf_import import MAX_BYTES, PdfImportError, ResumeDraft, import_resume_pdf
from tailoring.resume import parse_resume
from tailoring.tailor import BulletEdit, TailoredDraft, check_draft, tailor_resume, to_markdown

router = APIRouter()

UserId = Annotated[str, Path(pattern=r"^[a-z0-9_-]{1,40}$", description="e.g. anjali")]
SHOW_LABELS = ("strong fit", "fit", "stretch")


def get_pool(request: Request) -> ConnectionPool:
    return request.app.state.pool


def get_services(request: Request) -> Services:
    return request.app.state.services


def limit_llm(request: Request) -> None:
    """Dependency: refuse if this client made too many expensive calls recently."""
    request.app.state.llm_limiter.check(client_key(request))


Pool = Annotated[ConnectionPool, Depends(get_pool)]
Svc = Annotated[Services, Depends(get_services)]


def job_out(candidate: Candidate) -> JobOut:
    return JobOut(
        uid=candidate.uid,
        title=candidate.title,
        company=candidate.company,
        location=candidate.location,
        workplace_type=candidate.workplace_type,
        url=candidate.url,
        warnings=candidate.warnings,
    )


@router.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    """Opening the API's address in a browser shows the interactive docs."""
    return RedirectResponse("/docs")


@router.get("/health")
def health() -> dict:
    """Cheap liveness check. It deliberately does NOT touch the database: Render calls
    this every few seconds, and a DB query each time would keep Neon awake and use up
    its free compute hours."""
    return {"status": "ok"}


@router.get("/users/{user_id}/preferences", response_model=PreferencesOut)
def get_preferences(user_id: UserId, pool: Pool) -> PreferencesOut:
    with pool.connection() as connection:
        prefs = load_preferences(connection, user_id)
        has_resume = bool(load_resume(connection, user_id))
    return PreferencesOut(preferences=prefs, has_resume=has_resume)


@router.post("/users/{user_id}/chat", response_model=ChatOut, dependencies=[Depends(limit_llm)])
def chat(user_id: UserId, body: ChatIn, pool: Pool, services: Svc) -> ChatOut:
    with pool.connection() as connection:
        current = load_preferences(connection, user_id)

    def generate(system: str, prompt: str) -> Preferences:
        return services.generate(system, prompt, Preferences, 0.2)

    updated = update_preferences(current, body.message, generate)

    with pool.connection() as connection:
        save_preferences(connection, user_id, updated)
    return ChatOut(preferences=updated, changes=describe_changes(current, updated))


@router.put("/users/{user_id}/resume", response_model=ResumeOut)
def put_resume(user_id: UserId, body: ResumeIn, pool: Pool) -> ResumeOut:
    resume = parse_resume(body.markdown)
    if not resume.bullets:
        raise HTTPException(
            status_code=422,
            detail="No bullets found. Use '## Section' headings and '- ' bullet lines.",
        )
    with pool.connection() as connection:
        save_resume(connection, user_id, body.markdown)
    return ResumeOut(skills=len(resume.all_skills), bullets=len(resume.bullets))


@router.post(
    "/users/{user_id}/resume/pdf",
    response_model=ResumeImportOut,
    dependencies=[Depends(limit_llm)],
)
def import_resume(user_id: UserId, file: UploadFile, services: Svc) -> ResumeImportOut:
    """Read a PDF resume into our format. Returns it for review; it is NOT saved here.

    The user checks (and can edit) the result, then saves it with PUT /resume.
    """
    data = file.file.read(MAX_BYTES + 1)  # read one byte extra to detect "too big"

    def generate(system: str, prompt: str) -> ResumeDraft:
        return services.generate(system, prompt, ResumeDraft, 0.0)

    try:
        markdown, unverified = import_resume_pdf(data, generate)
    except PdfImportError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    resume = parse_resume(markdown)
    return ResumeImportOut(
        markdown=markdown,
        unverified=unverified,
        skills=len(resume.all_skills),
        bullets=len(resume.bullets),
    )


@router.get(
    "/users/{user_id}/recommendations",
    response_model=RecommendationsOut,
    dependencies=[Depends(limit_llm)],
)
def recommendations(
    user_id: UserId,
    pool: Pool,
    services: Svc,
    refresh: Annotated[bool, Query(description="ignore the saved result")] = False,
    limit: Annotated[int, Query(ge=1, le=10)] = 5,
) -> RecommendationsOut:
    with pool.connection() as connection:
        prefs = load_preferences(connection, user_id)
        cached = None if refresh else load_cached(connection, user_id, prefs)
    if not prefs.summary:
        raise HTTPException(status_code=404, detail="No preferences yet. Chat first.")
    if cached:
        try:
            out = RecommendationsOut.model_validate(cached)
        except pydantic.ValidationError:
            out = None  # saved by an older version of the app: treat as a cache miss
        if out is not None:
            out.picks = out.picks[:limit]
            out.cached = True
            return out

    # Embed the query BEFORE borrowing a connection: no pool slot held during the API call.
    query_vector = services.embed_query(build_query_text(prefs))
    with pool.connection() as connection:
        result = find_matches(connection, prefs, lambda _text: query_vector)

    def generate(system: str, prompt: str) -> Judgements:
        return services.generate(system, prompt, Judgements, 0.1)

    recommendations_, _ = judge_shortlist(prefs, result.shortlist, generate)
    picks = [
        Pick(job=job_out(r.candidate), label=r.label, reason=r.reason, to_check=r.to_check)
        for r in recommendations_
        if r.label in SHOW_LABELS
    ][:10]
    out = RecommendationsOut(
        summary=prefs.summary,
        searched=result.searched,
        set_aside=[SetAside(reason=r, count=n) for r, n in result.exclusion_summary()],
        label_counts=dict(Counter(r.label for r in recommendations_)),
        picks=picks,
        created_at=datetime.now(UTC),
    )
    with pool.connection() as connection:
        save_cached(connection, user_id, prefs, out.model_dump(mode="json"))
    out.picks = out.picks[:limit]
    return out


@router.post("/users/{user_id}/tailor", response_model=TailorOut, dependencies=[Depends(limit_llm)])
def tailor(user_id: UserId, body: TailorIn, pool: Pool, services: Svc) -> TailorOut:
    with pool.connection() as connection:
        resume_md = load_resume(connection, user_id)
        row = connection.execute(
            "SELECT uid, title, company, location, workplace_type, url, description, "
            "ghost_flags FROM jobs WHERE uid = %s",
            (body.job_uid,),
        ).fetchone()
    if not resume_md:
        raise HTTPException(status_code=400, detail="Save your resume first.")
    if row is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    uid, title, company, location, workplace, url, description, flags = row

    def generate(system: str, prompt: str) -> TailoredDraft:
        return services.generate(system, prompt, TailoredDraft, 0.2)

    resume = parse_resume(resume_md)
    result = tailor_resume(resume, title, company, key_parts(description), generate)
    job = JobOut(
        uid=uid, title=title, company=company, location=location,
        workplace_type=workplace, url=url, warnings=[describe_flag(f) for f in flags],
    )  # fmt: skip
    return TailorOut(
        job=job,
        headline=result.headline,
        headline_problems=result.headline_problems,
        skills=result.skills,
        rejected_skills=result.rejected_skills,
        edits=[EditOut(**vars(edit)) for edit in result.edits],
        markdown=to_markdown(result, title, company),
    )


DOCUMENT_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


@router.post("/users/{user_id}/tailor/document")
def tailored_document(user_id: UserId, body: DocumentIn, pool: Pool) -> Response:
    """Download the tailored resume the user reviewed, as PDF or Word.

    No AI call: the content comes from the request. But the browser is never trusted,
    so the same grounding check runs again here; anything that fails is left out.
    """
    with pool.connection() as connection:
        resume_md = load_resume(connection, user_id)
        row = connection.execute(
            "SELECT title, company, description FROM jobs WHERE uid = %s", (body.job_uid,)
        ).fetchone()
    if not resume_md:
        raise HTTPException(status_code=400, detail="Save your resume first.")
    if row is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    title, company, description = row

    resume = parse_resume(resume_md)
    draft = TailoredDraft(
        headline=body.headline or "",
        skills=body.skills,
        edits=[BulletEdit(bullet_id=e.bullet_id, rewritten=e.rewritten) for e in body.edits],
    )
    checked = check_draft(draft, resume, key_parts(description))
    document = build_document(resume, checked)
    content = render_pdf(document) if body.format == "pdf" else render_docx(document)

    safe_company = "".join(c for c in company if c.isalnum()) or "job"
    filename = f"resume_{safe_company}.{body.format}"
    return Response(
        content=content,
        media_type=DOCUMENT_TYPES[body.format],
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/jobs/{uid}", response_model=JobOut)
def get_job(uid: str, pool: Pool) -> JobOut:
    with pool.connection() as connection:
        row = connection.execute(
            "SELECT uid, title, company, location, workplace_type, url, ghost_flags "
            "FROM jobs WHERE uid = %s",
            (uid,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    uid, title, company, location, workplace, url, flags = row
    return JobOut(
        uid=uid, title=title, company=company, location=location,
        workplace_type=workplace, url=url, warnings=[describe_flag(f) for f in flags],
    )  # fmt: skip
