import logging
import requests
from typing import List
from models import JobListing
from adapters.base import BaseJobAdapter

logger = logging.getLogger(__name__)


class AmazonAdapter(BaseJobAdapter):
    BASE_URL = "https://www.amazon.jobs/en/search.json"

    def __init__(self):
        super().__init__("Amazon")

    def fetch_jobs(self, query: str = "Java", location: str = "India") -> List[JobListing]:
        results: List[JobListing] = []
        params = {
            "base_query": query,
            "country": "IND",
            "result_limit": 30,
            "sort": "recent"
        }
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json"
        }
        try:
            resp = requests.get(self.BASE_URL, params=params, headers=headers, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            jobs = data.get("jobs", [])

            for j in jobs:
                job_id = str(j.get("id") or j.get("job_path", ""))
                title = j.get("title", "")
                loc = j.get("location", "India")
                job_path = j.get("job_path", "")
                url = f"https://www.amazon.jobs{job_path}" if job_path.startswith("/") else job_path
                posted = j.get("posted_date", "")
                desc = j.get("description_teaser", "")
                basic_qual = j.get("basic_qualifications", "")
                pref_qual = j.get("preferred_qualifications", "")
                full_jd = f"{desc} {basic_qual} {pref_qual}"
                category = j.get("job_category", "Engineering")

                results.append(
                    JobListing(
                        id=job_id,
                        company="Amazon",
                        title=title,
                        location=loc,
                        url=url,
                        posted_date=posted,
                        description_snippet=desc,
                        full_description=full_jd,
                        team=category
                    )
                )
        except Exception as e:
            logger.error(f"Error fetching jobs from Amazon: {e}")

        return results
