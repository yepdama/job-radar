import sqlite3
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any, Tuple, Iterable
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
        # Add columns introduced after the first schema
        for column in ("updated_at TEXT", "last_checked_at TEXT", "pending_alerts TEXT",
                       "missed_scans INTEGER DEFAULT 0", "alerted_on TEXT"):
            try:
                conn.execute(f"ALTER TABLE jobs ADD COLUMN {column}")
            except sqlite3.OperationalError:
                pass  # column already exists

        # Latest scan result per company
        conn.execute("""
            CREATE TABLE IF NOT EXISTS scan_health (
                company TEXT PRIMARY KEY,
                checked_at TEXT NOT NULL,
                status TEXT NOT NULL,
                fetched INTEGER NOT NULL,
                error TEXT,
                last_count INTEGER
            )
        """)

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


def save_job(job: JobListing, status: str = "new", pending_alerts: Iterable[str] = ()) -> bool:
    """Save a job listing. Returns True if inserted, False if already exists."""
    if is_job_seen(job.dedupe_key):
        return False
    with get_db() as conn:
        conn.execute("""
            INSERT INTO jobs (
                dedupe_key, company, job_id, title, location, url,
                posted_date, description_snippet, team, matched_skills,
                match_reason, score, status, discovered_at, updated_at, pending_alerts
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            datetime.utcnow().isoformat(),
            ",".join(pending_alerts)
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
    if days < 1:
        raise ValueError(f"days must be at least 1, got {days}")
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


def get_pending_alerts() -> List[Dict[str, Any]]:
    """Jobs still 'new' whose alert has not reached every channel."""
    with get_db() as conn:
        rows = conn.execute("""
            SELECT * FROM jobs
            WHERE status = 'new' AND pending_alerts <> ''
            ORDER BY score DESC
        """).fetchall()
        return [dict(row) for row in rows]


def set_pending_alerts(dedupe_key: str, channels: Iterable[str]):
    with get_db() as conn:
        conn.execute("UPDATE jobs SET pending_alerts = ? WHERE dedupe_key = ?",
                     (",".join(channels), dedupe_key))


def mark_alerted(dedupe_key: str, day: str):
    with get_db() as conn:
        conn.execute("UPDATE jobs SET alerted_on = COALESCE(alerted_on, ?) WHERE dedupe_key = ?",
                     (day, dedupe_key))


def count_alerted_on(day: str) -> int:
    with get_db() as conn:
        return conn.execute("SELECT count(*) FROM jobs WHERE alerted_on = ?", (day,)).fetchone()[0]


def track_presence(company: str, seen_keys: Iterable[str], full_board: bool,
                   close_after: int = 2) -> int:
    """
    Update stored jobs from one successful fetch. Returns how many were closed.
    A seen job is open. On a full board, a 'new' job missing `close_after` times in a row is expired.
    """
    seen = set(seen_keys)
    closed = 0
    # An empty result proves nothing: boards also return nothing when they break
    if not seen:
        return closed
    now = datetime.utcnow().isoformat()
    with get_db() as conn:
        rows = conn.execute(
            "SELECT dedupe_key, status, missed_scans FROM jobs WHERE company = ?", (company,)
        ).fetchall()
        for row in rows:
            key = row["dedupe_key"]
            if key in seen:
                conn.execute("""
                    UPDATE jobs SET missed_scans = 0,
                        status = CASE WHEN status = 'expired' THEN 'new' ELSE status END
                    WHERE dedupe_key = ?
                """, (key,))
            elif full_board and row["status"] == "new":
                missed = (row["missed_scans"] or 0) + 1
                status = "expired" if missed >= close_after else "new"
                closed += status == "expired"
                conn.execute(
                    "UPDATE jobs SET missed_scans = ?, status = ?, updated_at = ? WHERE dedupe_key = ?",
                    (missed, status, now, key))
    return closed


def record_health(company: str, fetched: int = 0, error: Optional[str] = None):
    """Store the latest scan result. last_count keeps the last non-zero fetch."""
    status = "failed" if error else "ok" if fetched else "empty"
    with get_db() as conn:
        conn.execute("""
            INSERT INTO scan_health (company, checked_at, status, fetched, error, last_count)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(company) DO UPDATE SET
                checked_at = excluded.checked_at, status = excluded.status,
                fetched = excluded.fetched, error = excluded.error,
                last_count = COALESCE(excluded.last_count, scan_health.last_count)
        """, (company, datetime.utcnow().isoformat(), status, fetched, error, fetched or None))


def get_companies() -> List[Dict[str, Any]]:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT company, count(*) AS jobs FROM jobs GROUP BY company ORDER BY company").fetchall()
        return [dict(row) for row in rows]


def get_all_health() -> List[Dict[str, Any]]:
    """Latest scan result per company, problems first."""
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM scan_health ORDER BY status = 'ok', company").fetchall()
        return [dict(row) for row in rows]


def get_health_problems() -> List[Dict[str, Any]]:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM scan_health WHERE status <> 'ok' ORDER BY company").fetchall()
        return [dict(row) for row in rows]
