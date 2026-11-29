import json
import logging
import time
import requests
from typing import List
from models import JobListing
from adapters.base import BaseJobAdapter
from db import is_job_seen
from matcher import filter_reason

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml"
}


class AdobeAdapter(BaseJobAdapter):
    """Adapter for Adobe (Phenom People talent platform)."""

    SEARCH_URL = "https://careers.adobe.com/us/en/search-results"

    JOB_URL = "https://careers.adobe.com/us/en/job/{id}"
    PAGE_SIZE = 10
    # shortcut: first 50 search results only, raise if India openings fall past page 5
    MAX_PAGES = 5
    PAUSE = 0.5

    def __init__(self):
        super().__init__("Adobe")

    def fetch_jobs(self, query: str = "Software", location: str = "India") -> List[JobListing]:
        results: List[JobListing] = []
        search_kw = query if query and query.lower() not in ["java", "backend"] else "Software"
        jobs: list = []
        for page in range(self.MAX_PAGES):
            if page:
                time.sleep(self.PAUSE)
            # The page ignores a location parameter, so the country goes in the keywords
            params = {"keywords": f"{search_kw} {location}".strip(), "from": page * self.PAGE_SIZE}
            try:
                data = self._page_data(self.SEARCH_URL, params)
                batch = data["eagerLoadRefineSearch"]["data"]["jobs"]
            except Exception as e:
                if not jobs:
                    raise
                logger.warning(f"Adobe: stopped after {len(jobs)} results: {e}")
                break
            jobs.extend(batch)
            if len(batch) < self.PAGE_SIZE:
                break

        for j in jobs:
            job_id = str(j.get("jobId") or j.get("jobSeqNo", ""))
            title = j.get("title", "")
            city = j.get("city", "")
            country = j.get("country", "")
            places = j.get("multi_location") or [f"{city}, {country}".strip(", ")]
            loc_str = "; ".join(places)

            # Apply link
            apply_url = j.get("applyUrl") or f"https://careers.adobe.com/us/en/job/{j.get('jobSeqNo', '')}"
            posted_date = j.get("postedDate", "")
            category = j.get("category", "")

            results.append(
                JobListing(
                    id=job_id,
                    company="Adobe",
                    title=title,
                    location=loc_str,
                    url=apply_url,
                    posted_date=posted_date,
                    description_snippet=f"Category: {category}",
                    team=category
                )
            )

        self._add_descriptions(results)
        return results

    def _add_descriptions(self, jobs: List[JobListing]):
        # Only new jobs that could pass the hard filters are worth a request
        wanted = [j for j in jobs
                  if not filter_reason(j.title, j.location) and not is_job_seen(j.dedupe_key)]
        for job in wanted:
            time.sleep(self.PAUSE)
            try:
                data = self._page_data(self.JOB_URL.format(id=job.id))
                job.full_description = data["jobDetail"]["data"]["job"]["description"]
            except Exception as e:
                logger.warning(f"Adobe: no description for {job.id}: {e}")

    def _page_data(self, url: str, params: dict | None = None) -> dict:
        """The JSON object each careers page embeds for its own scripts."""
        resp = requests.get(url, params=params, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        start_tag = "phApp.ddo = "
        idx = resp.text.find(start_tag)
        if idx == -1:
            raise ValueError("Adobe page no longer contains its job data")
        return json.JSONDecoder().raw_decode(resp.text, idx + len(start_tag))[0]
