import logging
import requests
from typing import List
from models import JobListing
from adapters.base import BaseJobAdapter
from db import is_job_seen

logger = logging.getLogger(__name__)


class PhonePeAdapter(BaseJobAdapter):
    """Adapter for PhonePe (hosted on SmartRecruiters)."""

    BASE_URL = "https://api.smartrecruiters.com/v1/companies/PhonePeLimited/postings"

    def __init__(self):
        super().__init__("PhonePe")

    def fetch_jobs(self, query: str = "Java", location: str = "India") -> List[JobListing]:
        results: List[JobListing] = []
        search_terms = [query] if query else ["Java", "Backend"]
        seen_ids = set()

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json"
        }

        for term in search_terms:
            params = {"limit": 30, "q": term}
            try:
                resp = requests.get(self.BASE_URL, params=params, headers=headers, timeout=12)
                if resp.status_code != 200:
                    continue
                data = resp.json()
                postings = data.get("content", [])

                for p in postings:
                    job_id = str(p.get("id"))
                    if job_id in seen_ids:
                        continue
                    seen_ids.add(job_id)

                    title = p.get("name", "")
                    loc_data = p.get("location", {})
                    loc_str = loc_data.get("fullLocation") or loc_data.get("city", "India")
                    url = f"https://www.smartrecruiters.com/PhonePeLimited/{job_id}"
                    released_date = p.get("releasedDate", "")
                    
                    func = p.get("function", {}).get("label", "")
                    exp = p.get("experienceLevel", {}).get("label", "")
                    snippet = f"Function: {func} | Experience: {exp}"

                    # Only fetch full JD if the job hasn't been seen yet
                    full_jd = f"{title} {func}"
                    if not is_job_seen(f"phonepe::{job_id}"):
                        try:
                            det_url = f"{self.BASE_URL}/{job_id}"
                            det_resp = requests.get(det_url, headers=headers, timeout=4)
                            if det_resp.status_code == 200:
                                det_data = det_resp.json()
                                sections = det_data.get("jobAd", {}).get("sections", {})
                                jd_text = sections.get("jobDescription", {}).get("text", "")
                                qual_text = sections.get("qualifications", {}).get("text", "")
                                full_jd = f"{jd_text} {qual_text}"
                        except Exception as ex:
                            logger.debug(f"Could not fetch full PhonePe JD for {job_id}: {ex}")

                    results.append(
                        JobListing(
                            id=job_id,
                            company="PhonePe",
                            title=title,
                            location=loc_str,
                            url=url,
                            posted_date=released_date,
                            description_snippet=snippet,
                            full_description=full_jd,
                            team=func
                        )
                    )
            except Exception as e:
                logger.error(f"Error fetching jobs from PhonePe for term '{term}': {e}")

        return results
