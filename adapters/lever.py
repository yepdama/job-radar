import logging
import requests
from typing import List
from models import JobListing
from adapters.base import BaseJobAdapter

logger = logging.getLogger(__name__)


class GenericLeverAdapter(BaseJobAdapter):
    """Reusable adapter for any company hosted on Lever ATS."""

    def __init__(self, company_name: str, site_id: str):
        super().__init__(company_name)
        self.site_id = site_id
        self.base_url = f"https://api.lever.co/v0/postings/{site_id}?mode=json"

    def fetch_jobs(self, query: str = "", location: str = "") -> List[JobListing]:
        results: List[JobListing] = []
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json"
        }

        try:
            resp = requests.get(self.base_url, headers=headers, timeout=15)
            if resp.status_code == 404:
                return results
            resp.raise_for_status()

            postings = resp.json()
            if not isinstance(postings, list):
                return results

            for p in postings:
                job_id = str(p.get("id"))
                title = p.get("text", "")
                categories = p.get("categories", {})
                loc = categories.get("location", "")
                team = categories.get("team") or categories.get("department", "")
                apply_url = p.get("hostedUrl", "")
                created_at = str(p.get("createdAt", ""))
                description = p.get("descriptionPlain", "")

                results.append(
                    JobListing(
                        id=job_id,
                        company=self.company_name,
                        title=title,
                        location=loc,
                        url=apply_url,
                        posted_date=created_at,
                        description_snippet=description[:300] if description else "",
                        full_description=description,
                        team=team
                    )
                )
        except Exception as e:
            logger.error(f"Error fetching Lever jobs for {self.company_name}: {e}")

        return results
