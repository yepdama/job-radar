import logging
import requests
from typing import List
from models import JobListing
from adapters.base import BaseJobAdapter

logger = logging.getLogger(__name__)


class GenericGreenhouseAdapter(BaseJobAdapter):
    """Reusable adapter for any company on Greenhouse ATS."""

    def __init__(self, company_name: str, board_token: str):
        super().__init__(company_name)
        self.board_token = board_token
        self.base_url = f"https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs"

    def fetch_jobs(self, query: str = "", location: str = "") -> List[JobListing]:
        results: List[JobListing] = []
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json"
        }
        params = {"content": "true"}

        try:
            resp = requests.get(self.base_url, headers=headers, params=params, timeout=20)
            if resp.status_code == 404:
                return results
            resp.raise_for_status()
            data = resp.json()
            jobs = data.get("jobs", [])

            for j in jobs:
                job_id = str(j.get("id"))
                title = j.get("title", "")
                loc = j.get("location", {}).get("name", "")
                url = j.get("absolute_url", "")
                updated = j.get("updated_at", "")
                content = j.get("content", "")

                results.append(
                    JobListing(
                        id=job_id,
                        company=self.company_name,
                        title=title,
                        location=loc,
                        url=url,
                        posted_date=updated,
                        description_snippet="",
                        full_description=content
                    )
                )
        except Exception as e:
            logger.error(f"Error fetching Greenhouse jobs for {self.company_name}: {e}")

        return results
