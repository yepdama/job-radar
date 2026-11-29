from abc import ABC, abstractmethod
from typing import List
from models import JobListing


class BaseJobAdapter(ABC):
    """Abstract base adapter for company career portals."""

    company_name: str
    # True when one fetch returns every open posting, so a missing job really is gone
    full_board = False

    def __init__(self, company_name: str):
        self.company_name = company_name

    @abstractmethod
    def fetch_jobs(self, query: str = "Java", location: str = "India") -> List[JobListing]:
        """Fetch job postings matching the query and location. Raise on failure."""
        pass
