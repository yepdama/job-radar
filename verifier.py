import logging
import requests
from typing import Dict, Any
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from db import get_db, init_db, update_job_status

logger = logging.getLogger(__name__)

EXPIRED_PHRASES = [
    "no longer available",
    "job has been filled",
    "position is closed",
    "posting has expired",
    "job expired",
    "not accepting applications",
    "404 not found",
    "page not found"
]


def check_single_job_active(job: Dict[str, Any]) -> bool:
    """
    Checks if a job posting is still active.
    Returns True if active, False if expired/closed.
    """
    url = job.get("url")
    company = job.get("company", "").lower()
    job_id = job.get("job_id")

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "text/html,application/json"
    }

    try:
        # Fast API check for Greenhouse boards
        if "greenhouse.io" in url or company in ["stripe", "databricks", "coinbase", "airbnb", "figma", "rubrik", "mongodb", "okta", "elastic", "reddit", "pinterest", "robinhood", "gitlab", "brex"]:
            # If we know the board token, direct API check is instant
            api_url = f"https://boards-api.greenhouse.io/v1/boards/{company}/jobs/{job_id}"
            try:
                r = requests.get(api_url, headers=headers, timeout=5)
                if r.status_code == 404:
                    return False
                if r.status_code == 200:
                    return True
            except Exception:
                pass

        # Standard HTTP check for other company pages
        resp = requests.get(url, headers=headers, allow_redirects=True, timeout=8)
        if resp.status_code in [404, 410]:
            return False

        # If redirected to generic careers home or search page
        final_url = resp.url.lower()
        if final_url.endswith("/search") or final_url.endswith("/careers") or final_url.endswith("/jobs"):
            if not url.lower().endswith("/search"):
                return False

        # Content keyword check
        text_lower = resp.text[:2000].lower()
        if any(phrase in text_lower for phrase in EXPIRED_PHRASES):
            return False

        return True

    except Exception:
        # On connection errors / timeouts, don't prematurely expire
        return True


def verify_active_jobs(limit: int = 100, max_workers: int = 10) -> Dict[str, int]:
    """
    Audits jobs currently in 'new' status and marks expired ones.
    Returns summary stats: {'checked': X, 'active': Y, 'expired': Z}.
    """
    init_db()
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("""
            SELECT dedupe_key, company, job_id, url, title 
            FROM jobs 
            WHERE status = 'new' 
            ORDER BY last_checked_at ASC, discovered_at ASC 
            LIMIT ?
        """, (limit,))
        candidates = [dict(row) for row in cur.fetchall()]

    if not candidates:
        return {"checked": 0, "active": 0, "expired": 0}

    checked_count = len(candidates)
    expired_count = 0
    active_count = 0

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_job = {
            executor.submit(check_single_job_active, job): job
            for job in candidates
        }
        for future in as_completed(future_to_job):
            job = future_to_job[future]
            try:
                is_active = future.result()
                if not is_active:
                    update_job_status(job["dedupe_key"], "expired")
                    expired_count += 1
                else:
                    active_count += 1
            except Exception as e:
                logger.error(f"Error verifying job {job.get('dedupe_key')}: {e}")
                active_count += 1

    # Stamp each audit so the next one starts with never-checked, then least recently checked
    checked_at = datetime.utcnow().isoformat()
    with get_db() as conn:
        conn.executemany(
            "UPDATE jobs SET last_checked_at = ? WHERE dedupe_key = ?",
            [(checked_at, job["dedupe_key"]) for job in candidates]
        )

    return {
        "checked": checked_count,
        "active": active_count,
        "expired": expired_count
    }


if __name__ == "__main__":
    print("Running job validity audit...")
    stats = verify_active_jobs(limit=20)
    print(f"Audit completed: {stats}")
