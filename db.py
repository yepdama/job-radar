import sqlite3
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any, Tuple
from pathlib import Path
from models import JobListing

DB_PATH = Path(__file__).parent / "jobs.db"


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                dedupe_key TEXT PRIMARY KEY,
                company TEXT NOT NULL,
                job_id TEXT NOT NULL,
                title TEXT NOT NULL,
                location TEXT,
                url TEXT NOT NULL,
                posted_date TEXT,
                description_snippet TEXT,
                team TEXT,
                matched_skills TEXT,
                match_reason TEXT,
                score REAL DEFAULT 0.0,
                status TEXT DEFAULT 'new',
                discovered_at TEXT NOT NULL
            )
        """)
        # Ensure updated_at column exists
        try:
            conn.execute("ALTER TABLE jobs ADD COLUMN updated_at TEXT")
        except sqlite3.OperationalError:
            pass  # column already exists

        # Add indexes for fast querying
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_score ON jobs(score DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs(company)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_discovered ON jobs(discovered_at DESC)")
        conn.commit()


def is_job_seen(dedupe_key: str) -> bool:
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM jobs WHERE dedupe_key = ?", (dedupe_key,))
        return cur.fetchone() is not None


def save_job(job: JobListing, status: str = "new") -> bool:
    """Save a job listing. Returns True if inserted, False if already exists."""
    if is_job_seen(job.dedupe_key):
        return False
    with get_db() as conn:
        conn.execute("""
            INSERT INTO jobs (
                dedupe_key, company, job_id, title, location, url,
                posted_date, description_snippet, team, matched_skills,
                match_reason, score, status, discovered_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            job.dedupe_key,
            job.company,
            job.id,
            job.title,
            job.location,
            job.url,
            job.posted_date,
            job.description_snippet,
            job.team,
            ", ".join(job.matched_skills),
            job.match_reason,
            job.score,
            status,
            job.discovered_at,
            datetime.utcnow().isoformat()
        ))
        conn.commit()
    return True


def update_job_status(dedupe_key: str, status: str) -> bool:
    """Updates status ('new', 'applied', 'interviewing', 'archived', 'expired')."""
    valid_statuses = {"new", "applied", "interviewing", "archived", "expired"}
    if status not in valid_statuses:
        raise ValueError(f"Invalid status: {status}. Must be one of {valid_statuses}")
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("""
            UPDATE jobs 
            SET status = ?, updated_at = ? 
            WHERE dedupe_key = ?
        """, (status, datetime.utcnow().isoformat(), dedupe_key))
        conn.commit()
        return cur.rowcount > 0


def get_jobs_filtered(
    status: Optional[str] = None,
    company: Optional[str] = None,
    min_score: float = 45.0,
    sort_by: str = "score",
    search: Optional[str] = None,
    limit: int = 20,
    offset: int = 0
) -> Tuple[List[Dict[str, Any]], int]:
    """
    Query jobs with filters, search, sorting ('score' or 'newest'), and pagination.
    Returns: (jobs_list, total_count)
    """
    where_clauses = ["1=1"]
    params: List[Any] = []

    if status and status != "all":
        where_clauses.append("status = ?")
        params.append(status)

    if company and company != "all":
        where_clauses.append("company = ?")
        params.append(company)

    if min_score > 0:
        where_clauses.append("score >= ?")
        params.append(min_score)

    if search:
        where_clauses.append("(title LIKE ? OR matched_skills LIKE ? OR location LIKE ?)")
        term = f"%{search}%"
        params.extend([term, term, term])

    where_sql = " AND ".join(where_clauses)

    with get_db() as conn:
        cur = conn.cursor()

        # 1. Get Total Matching Count
        count_sql = f"SELECT count(*) FROM jobs WHERE {where_sql}"
        cur.execute(count_sql, tuple(params))
        total_count = cur.fetchone()[0]

        # 2. Determine Order
        if sort_by == "newest":
            order_sql = "ORDER BY discovered_at DESC, score DESC"
        else:
            order_sql = "ORDER BY score DESC, discovered_at DESC"

        # 3. Get Paginated Records
        data_sql = f"SELECT * FROM jobs WHERE {where_sql} {order_sql} LIMIT ? OFFSET ?"
        data_params = params + [limit, offset]
        cur.execute(data_sql, tuple(data_params))
        jobs = [dict(row) for row in cur.fetchall()]

        return jobs, total_count


def get_all_jobs(status: Optional[str] = None, limit: int = 50) -> List[dict]:
    jobs, _ = get_jobs_filtered(status=status, limit=limit)
    return jobs


def get_database_stats(min_score: float = 45.0) -> Dict[str, Any]:
    """Returns overview counts strictly for matched jobs in DB."""
    with get_db() as conn:
        cur = conn.cursor()

        # Total matched jobs
        cur.execute("SELECT count(*) FROM jobs WHERE score >= ?", (min_score,))
        total_matched = cur.fetchone()[0]

        cur.execute("SELECT status, count(*) FROM jobs WHERE score >= ? GROUP BY status", (min_score,))
        status_counts = {row[0]: row[1] for row in cur.fetchall()}

        # High match jobs (score >= 70)
        cur.execute("SELECT count(*) FROM jobs WHERE score >= 70")
        high_matches = cur.fetchone()[0]

        # Top companies
        cur.execute("""
            SELECT company, count(*) 
            FROM jobs 
            WHERE score >= ? 
            GROUP BY company 
            ORDER BY count(*) DESC 
            LIMIT 8
        """, (min_score,))
        top_companies = {row[0]: row[1] for row in cur.fetchall()}

        return {
            "matched_jobs": total_matched,
            "new": status_counts.get("new", 0),
            "applied": status_counts.get("applied", 0),
            "interviewing": status_counts.get("interviewing", 0),
            "archived": status_counts.get("archived", 0),
            "expired": status_counts.get("expired", 0),
            "high_matches": high_matches,
            "top_companies": top_companies
        }


def cleanup_old_jobs(days: int = 90) -> int:
    """
    Deletes unapplied / expired / archived jobs older than `days` days.
    IMPORTANT: NEVER deletes jobs where status is 'applied' or 'interviewing'.
    """
    cutoff_date = (datetime.utcnow() - timedelta(days=days)).isoformat()
    with get_db() as conn:
        cur = conn.cursor()
        cur.execute("""
            DELETE FROM jobs 
            WHERE discovered_at < ? 
              AND status NOT IN ('applied', 'interviewing')
        """, (cutoff_date,))
        conn.commit()
        return cur.rowcount
