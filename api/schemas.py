"""Request and response shapes. FastAPI validates them and documents them at /docs."""

from datetime import datetime

from pydantic import BaseModel, Field

from memory.models import Preferences


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class ChatOut(BaseModel):
    preferences: Preferences
    changes: list[str]


class PreferencesOut(BaseModel):
    preferences: Preferences
    has_resume: bool


class ResumeIn(BaseModel):
    markdown: str = Field(min_length=20, max_length=30_000)


class ResumeOut(BaseModel):
    skills: int
    bullets: int


class JobOut(BaseModel):
    uid: str
    title: str
    company: str
    location: str | None
    workplace_type: str | None
    url: str
    warnings: list[str] = []


class Pick(BaseModel):
    job: JobOut
    label: str
    reason: str
    to_check: str


class SetAside(BaseModel):
    reason: str
    count: int


class RecommendationsOut(BaseModel):
    summary: str
    searched: int
    set_aside: list[SetAside]
    label_counts: dict[str, int]
    picks: list[Pick]
    cached: bool = False
    created_at: datetime


class TailorIn(BaseModel):
    job_uid: str = Field(min_length=3, max_length=200)


class EditOut(BaseModel):
    bullet_id: str
    section: str
    original: str
    rewritten: str
    accepted: bool
    problems: list[str]


class TailorOut(BaseModel):
    job: JobOut
    headline: str | None
    headline_problems: list[str]
    skills: list[str]
    rejected_skills: list[str]
    edits: list[EditOut]
    markdown: str
