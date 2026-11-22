import logging
import requests
from datetime import datetime
from typing import List
from models import JobListing
from adapters.base import BaseJobAdapter

logger = logging.getLogger(__name__)


class QualcommAdapter(BaseJobAdapter):
    """Adapter for Qualcomm (hosted on Eightfold AI)."""

    SEARCH_URL = "https://careers.qualcomm.com/api/pcsx/search"
    BASE_DOMAIN = "qualcomm.com"

    def __init__(self):
        super().__init__("Qualcomm")

    def fetch_jobs(self, query: str = "Java", location: str = "India") -> List[JobListing]:
        results: List[JobListing] = []
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json"
        }

        # Query Eightfold search API
        params = {
            "domain": self.BASE_DOMAIN,
            "query": query,
            "location": location,
            "start": 0
        }
        try:
            resp = requests.get(self.SEARCH_URL, params=params, headers=headers, timeout=12)
            if resp.status_code != 200:
                return results
            data = resp.json()
            positions = data.get("data", {}).get("positions", [])

            for p in positions:
                job_id = str(p.get("id") or p.get("displayJobId", ""))
                title = p.get("name", "")
                locs = p.get("locations", [])
                loc_str = ", ".join(locs) if isinstance(locs, list) else str(locs)
                pos_url = p.get("positionUrl", "")
                full_url = f"https://careers.qualcomm.com{pos_url}" if pos_url.startswith("/") else pos_url

                posted_ts = p.get("postedTs")
                posted_date = ""
                if posted_ts:
                    try:
                        posted_date = datetime.fromtimestamp(posted_ts).strftime("%Y-%m-%d")
                    except Exception:
                        posted_date = str(posted_ts)

                dept = p.get("department", "")

                results.append(
                    JobListing(
                        id=job_id,
                        company="Qualcomm",
                        title=title,
                        location=loc_str,
                        url=full_url,
                        posted_date=posted_date,
                        description_snippet=f"Department: {dept}",
                        full_description=f"{title} {dept}",
                        team=dept
                    )
                )
        except Exception as e:
            logger.error(f"Error fetching jobs from Qualcomm: {e}")

        return results
