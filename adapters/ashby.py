import requests
from typing import List
from models import JobListing
from adapters.base import BaseJobAdapter


class GenericAshbyAdapter(BaseJobAdapter):
    """Reusable adapter for any company hosted on Ashby ATS."""

    full_board = True

    def __init__(self, company_name: str, board_name: str):
        super().__init__(company_name)
        self.base_url = f"https://api.ashbyhq.com/posting-api/job-board/{board_name}"

    def fetch_jobs(self, query: str = "", location: str = "") -> List[JobListing]:
        results: List[JobListing] = []
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json"
        }

        resp = requests.get(self.base_url, headers=headers, timeout=30)
        resp.raise_for_status()

        for j in resp.json()["jobs"]:
            if not j.get("isListed", True):
                continue
            places = [j.get("location")] + [s.get("location") for s in j.get("secondaryLocations") or []]
            # isRemote is also true on some Hybrid roles, so workplaceType wins when present
            workplace = j.get("workplaceType")
            if workplace == "Remote" or (not workplace and j.get("isRemote")):
                places.append("Remote")

            results.append(
                JobListing(
                    id=str(j.get("id")),
                    company=self.company_name,
                    title=j.get("title", ""),
                    location="; ".join(p for p in places if p),
                    url=j.get("jobUrl", ""),
                    posted_date=j.get("publishedAt", ""),
                    full_description=j.get("descriptionPlain", ""),
                    team=j.get("team") or j.get("department")
                )
            )

        return results
