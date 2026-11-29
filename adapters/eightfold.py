import logging
import time
import requests
from datetime import datetime
from typing import List
from models import JobListing
from adapters.base import BaseJobAdapter
from db import is_job_seen
from matcher import filter_reason

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json"
}
BLOCKED = (403, 429)


class EightfoldAdapter(BaseJobAdapter):
    """Shared adapter for career sites powered by Eightfold AI."""

    DOMAIN = ""
    HOST = ""      # serves the search and detail APIs
    JOB_HOST = ""  # serves the human-readable posting
    # shortcut: first 100 results only, raise if relevant openings fall past page 10
    MAX_PAGES = 10
    PAUSE = 0.5    # seconds between requests, to stay under the rate limit

    def fetch_jobs(self, query: str = "Java", location: str = "India") -> List[JobListing]:
        results = [self._to_listing(p) for p in self._search(query, location)]
        self._add_descriptions(results)
        return results

    def _search(self, query: str, location: str) -> list:
        positions: list = []
        for page in range(self.MAX_PAGES):
            if page:
                time.sleep(self.PAUSE)
            params = {"domain": self.DOMAIN, "query": query, "location": location, "start": len(positions)}
            try:
                resp = requests.get(f"{self.HOST}/api/pcsx/search", params=params, headers=HEADERS, timeout=60)
                resp.raise_for_status()
                data = resp.json()["data"]
                batch = data["positions"]
            except Exception as e:
                if not positions:
                    raise
                logger.warning(f"{self.company_name}: stopped after {len(positions)} results: {e}")
                break
            positions.extend(batch)
            if not batch or len(positions) >= data.get("count", 0):
                break
        return positions

    def _to_listing(self, p: dict) -> JobListing:
        job_id = str(p.get("id") or p.get("displayJobId", ""))
        locations = p.get("locations", [])
        url = p.get("positionUrl") or f"/careers/job/{job_id}"
        posted = p.get("postedTs")
        dept = p.get("department") or ""
        return JobListing(
            id=job_id,
            company=self.company_name,
            title=p.get("name", ""),
            location=", ".join(locations) if isinstance(locations, list) else str(locations or ""),
            url=f"{self.JOB_HOST}{url}" if url.startswith("/") else url,
            posted_date=datetime.fromtimestamp(posted).strftime("%Y-%m-%d") if posted else "",
            description_snippet=f"Department: {dept}",
            team=dept
        )

    def _add_descriptions(self, jobs: List[JobListing]):
        # Only new jobs that could pass the hard filters are worth a request
        wanted = [j for j in jobs
                  if not filter_reason(j.title, j.location) and not is_job_seen(j.dedupe_key)]
        for job in wanted:
            time.sleep(self.PAUSE)
            try:
                resp = requests.get(
                    f"{self.HOST}/api/pcsx/position_details",
                    params={"position_id": job.id, "domain": self.DOMAIN, "hl": "en"},
                    headers=HEADERS, timeout=30
                )
                if resp.status_code in BLOCKED:
                    logger.warning(f"{self.company_name}: descriptions blocked ({resp.status_code}), "
                                   "the rest will be retried next scan")
                    break
                resp.raise_for_status()
                job.full_description = resp.json()["data"].get("jobDescription")
            except Exception as e:
                logger.warning(f"{self.company_name}: no description for {job.id}: {e}")
