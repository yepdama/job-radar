import json
import logging
import requests
from typing import List
from models import JobListing
from adapters.base import BaseJobAdapter

logger = logging.getLogger(__name__)


class AdobeAdapter(BaseJobAdapter):
    """Adapter for Adobe (Phenom People talent platform)."""

    SEARCH_URL = "https://careers.adobe.com/us/en/search-results"

    def __init__(self):
        super().__init__("Adobe")

    def fetch_jobs(self, query: str = "Software", location: str = "India") -> List[JobListing]:
        results: List[JobListing] = []
        search_kw = query if query and query.lower() not in ["java", "backend"] else "Software"
        params = {"keywords": search_kw}
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml"
        }

        try:
            resp = requests.get(self.SEARCH_URL, params=params, headers=headers, timeout=20)
            resp.raise_for_status()

            start_tag = "phApp.ddo = "
            idx = resp.text.find(start_tag)
            if idx == -1:
                return results

            sub = resp.text[idx + len(start_tag):]
            count, end_idx = 0, 0
            for i, c in enumerate(sub):
                if c == '{':
                    count += 1
                elif c == '}':
                    count -= 1
                    if count == 0:
                        end_idx = i + 1
                        break

            if end_idx == 0:
                return results

            ddo_data = json.loads(sub[:end_idx])
            eager = ddo_data.get("eagerLoadRefineSearch", {})
            jobs = eager.get("data", {}).get("jobs", [])

            for j in jobs:
                job_id = str(j.get("jobId") or j.get("jobSeqNo", ""))
                title = j.get("title", "")
                city = j.get("city", "")
                country = j.get("country", "")
                loc_str = f"{city}, {country}".strip(", ")
                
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
                        description_snippet=f"Category: {category}"
                    )
                )
        except Exception as e:
            logger.error(f"Error fetching Adobe jobs: {e}")

        return results
