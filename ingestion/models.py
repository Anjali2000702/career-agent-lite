"""The common Job format that every job source is converted into."""

import hashlib
from datetime import datetime

from pydantic import BaseModel, Field


class Job(BaseModel):
    """One job posting, in the same shape no matter which site it came from."""

    source: str  # which API it came from, e.g. "greenhouse" or "lever"
    source_id: str  # the job's ID on that site
    company: str
    title: str
    location: str | None = None
    workplace_type: str | None = None  # "remote", "hybrid", "onsite", or None if unknown
    url: str  # where a candidate applies
    description: str  # plain text, HTML removed
    departments: list[str] = Field(default_factory=list)
    posted_at: datetime | None = None  # when the job first went live
    updated_at: datetime | None = None  # when it was last edited

    @property
    def uid(self) -> str:
        """A globally unique key, since two sites can reuse the same ID."""
        return f"{self.source}:{self.source_id}"

    @property
    def content_hash(self) -> str:
        """Fingerprint of the text we embed. If it changes, the job needs a new embedding."""
        text = f"{self.title}\n{self.description}"
        return hashlib.sha256(text.encode("utf-8")).hexdigest()
