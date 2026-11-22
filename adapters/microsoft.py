import logging
import requests
from typing import List
from models import JobListing
from adapters.base import BaseJobAdapter

logger = logging.getLogger(__name__)


class MicrosoftAdapter(BaseJobAdapter):
    """Adapter for Microsoft Careers (powered by Eightfold AI)."""

    SEARCH_URL = "https://apply.careers.microsoft.com/api/pcsx/search"
    DETAILS_URL = "https://apply.careers.microsoft.com/api/pcsx/position_details"

    def __init__(self):
        super().__init__("Microsoft")

    def fetch_jobs(self, query: str = "Java", location: str = "India") -> List[JobListing]:
        results: List[JobListing] = []
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json"
        }

        # Query Eightfold search API
        params = {
            "domain": "microsoft.com",
            "query": query,
            "location": location,
            "start": 0
        }

        try:
            resp = requests.get(self.SEARCH_URL, params=params, headers=headers, timeout=15)
            if resp.status_code == 429:
                logger.warning("Microsoft careers API rate-limited (429). Skipping this cycle.")
                return results
            resp.raise_for_status()

            data = resp.json()
            positions = data.get("data", {}).get("positions", [])

            for p in positions:
                job_id = str(p.get("id") or p.get("displayJobId", ""))
                title = p.get("name", "")
                locs = p.get("locations", [])
                loc_str = ", ".join(locs) if isinstance(locs, list) else str(locs or "India")
                pos_url = p.get("positionUrl", "")
                full_url = f"https://jobs.careers.microsoft.com{pos_url}" if pos_url.startswith("/") else (pos_url or f"https://jobs.careers.microsoft.com/global/en/job/{job_id}")
                dept = p.get("department", "Engineering")

                results.append(
                    JobListing(
                        id=job_id,
                        company="Microsoft",
                        title=title,
                        location=loc_str,
                        url=full_url,
                        posted_date=p.get("postedDate", ""),
                        description_snippet=f"Department: {dept}",
                        team=dept
                    )
                )
        except Exception as e:
            logger.error(f"Error fetching Microsoft jobs: {e}")

        return results
