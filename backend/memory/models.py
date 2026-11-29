"""The structured shape of a user's job preferences."""

from typing import Literal

from pydantic import BaseModel, Field

WorkplaceType = Literal["remote", "hybrid", "onsite"]
Seniority = Literal["intern", "entry", "mid", "senior", "staff"]


class Dealbreaker(BaseModel):
    """Something that rules a job out completely."""

    kind: Literal["company", "location", "workplace_type", "seniority", "keyword"]
    value: str  # e.g. "fintech", "onsite", "Paytm"
    reason: str  # the user's own reason, in a few words


class Preferences(BaseModel):
    target_roles: list[str] = Field(default_factory=list)
    seniority: list[Seniority] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    workplace_types: list[WorkplaceType] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    interests: list[str] = Field(default_factory=list)  # domains, problems, product types
    dealbreakers: list[Dealbreaker] = Field(default_factory=list)
    summary: str = ""  # one sentence restating what the user wants
