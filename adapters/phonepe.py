import logging
import requests
from concurrent.futures import ThreadPoolExecutor
from typing import List
from models import JobListing
from adapters.base import BaseJobAdapter
from db import is_job_seen

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json"
}


class PhonePeAdapter(BaseJobAdapter):
    """Adapter for PhonePe (hosted on SmartRecruiters)."""

    BASE_URL = "https://api.smartrecruiters.com/v1/companies/PhonePeLimited/postings"
    PAGE_SIZE = 100  # SmartRecruiters maximum
    full_board = True

    def __init__(self):
        super().__init__("PhonePe")

    def fetch_jobs(self, query: str = "", location: str = "") -> List[JobListing]:
        # query is ignored: searching this board for "Java" returns nothing, so the matcher filters instead
        postings = []
        while True:
            params = {"limit": self.PAGE_SIZE, "offset": len(postings)}
            resp = requests.get(self.BASE_URL, params=params, headers=HEADERS, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            page = data["content"]
            postings.extend(page)
            if len(postings) >= data.get("totalFound", 0):
                break
            if not page:
                raise ValueError(f"PhonePe listing stopped early at {len(postings)} postings")

        # One detail request per unseen posting, so run them in parallel
        with ThreadPoolExecutor(max_workers=8) as executor:
            return list(executor.map(self._to_listing, postings))

    def _to_listing(self, p: dict) -> JobListing:
        job_id = str(p.get("id"))
        title = p.get("name", "")
        loc_data = p.get("location", {})
        func = p.get("function", {}).get("label", "")
        exp = p.get("experienceLevel", {}).get("label", "")

        # Only fetch full JD if the job hasn't been seen yet
        full_jd = f"{title} {func}"
        if not is_job_seen(f"phonepe::{job_id}"):
            try:
                det_resp = requests.get(f"{self.BASE_URL}/{job_id}", headers=HEADERS, timeout=10)
                det_resp.raise_for_status()
                sections = det_resp.json().get("jobAd", {}).get("sections", {})
                jd_text = sections.get("jobDescription", {}).get("text", "")
                qual_text = sections.get("qualifications", {}).get("text", "")
                full_jd = f"{jd_text} {qual_text}"
            except Exception as ex:
                logger.warning(f"Could not fetch full PhonePe JD for {job_id}: {ex}")

        return JobListing(
            id=job_id,
            company="PhonePe",
            title=title,
            location=loc_data.get("fullLocation") or loc_data.get("city", "India"),
            url=f"https://www.smartrecruiters.com/PhonePeLimited/{job_id}",
            posted_date=p.get("releasedDate", ""),
            description_snippet=f"Function: {func} | Experience: {exp}",
            full_description=full_jd,
            team=func
        )
