from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field


class JobListing(BaseModel):
    id: str
    company: str
    title: str
    location: str
    url: str
    posted_date: Optional[str] = None
    description_snippet: Optional[str] = None
    full_description: Optional[str] = None
    team: Optional[str] = None
    matched_skills: List[str] = Field(default_factory=list)
    match_reason: Optional[str] = None
    tags: List[str] = Field(default_factory=list)
    score: float = 0.0
    discovered_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())

    @property
    def dedupe_key(self) -> str:
        """Unique compound key across companies."""
        return f"{self.company.lower()}::{self.id}"
