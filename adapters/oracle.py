import logging
import requests
from typing import List
from models import JobListing
from adapters.base import BaseJobAdapter

logger = logging.getLogger(__name__)


class OracleAdapter(BaseJobAdapter):
    """Adapter for Oracle Recruiting Cloud (Candidate Experience REST API)."""

    BASE_URL = "https://eeho.fa.us2.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
    JOB_URL_TEMPLATE = "https://eeho.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/jobsearch/job/{id}"

    def __init__(self):
        super().__init__("Oracle")

    def fetch_jobs(self, query: str = "Java", location: str = "India") -> List[JobListing]:
        results: List[JobListing] = []
        
        # Build finder string
        finder_parts = ["siteNumber=CX", f"keyword={query}", "limit=30", "sortBy=POSTING_DATES_DESC"]
        params = {
            "onlyData": "true",
            "expand": "requisitionList.secondaryLocations",
            "finder": f"findReqs;{','.join(finder_parts)}"
        }
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json"
        }

        try:
            resp = requests.get(self.BASE_URL, params=params, headers=headers, timeout=20)
            resp.raise_for_status()
            data = resp.json()
            items = data.get("items", [])
            if not items:
                return results

            req_list = items[0].get("requisitionList", [])
            for req in req_list:
                job_id = str(req.get("Id", ""))
                title = req.get("Title", "")
                loc = req.get("PrimaryLocation", "")
                posted_date = req.get("PostedDate", "")
                desc = req.get("ShortDescriptionStr", "")
                qual = req.get("ExternalQualificationsStr", "")
                resp_text = req.get("ExternalResponsibilitiesStr", "")
                full_jd = f"{desc} {qual} {resp_text}".strip()
                dept = req.get("Department") or req.get("JobFunction", "Software Engineering")
                url = self.JOB_URL_TEMPLATE.format(id=job_id)

                results.append(
                    JobListing(
                        id=job_id,
                        company="Oracle",
                        title=title,
                        location=loc,
                        url=url,
                        posted_date=posted_date,
                        description_snippet=desc[:300] if desc else "",
                        full_description=full_jd,
                        team=dept
                    )
                )
        except Exception as e:
            logger.error(f"Error fetching Oracle jobs: {e}")

        return results
