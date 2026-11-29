import json
import sys
import time
import argparse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from dotenv import load_dotenv
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from db import (
    init_db, save_job, get_jobs_filtered, update_job_status, get_pending_alerts,
    set_pending_alerts, track_presence, record_health, get_health_problems,
    mark_alerted, count_alerted_on
)
from matcher import score_job, filter_reason
from models import JobListing
from notifier import Notifier
from adapters import (
    AmazonAdapter,
    QualcommAdapter,
    PhonePeAdapter,
    OracleAdapter,
    AdobeAdapter,
    MicrosoftAdapter,
    GenericGreenhouseAdapter,
    GenericLeverAdapter,
    GenericAshbyAdapter
)

DAILY_ALERT_LIMIT = 8

console = Console()
BASE_DIR = Path(__file__).parent
CONFIG_PATH = BASE_DIR / "config.json"
load_dotenv(BASE_DIR / ".env")


def load_config() -> dict:
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def local_day(utc_iso: str) -> date:
    return datetime.fromisoformat(utc_iso).replace(tzinfo=timezone.utc).astimezone().date()


def posted_within(posted: str, hours: int, now: datetime = None) -> bool:
    """
    True if a posting date is at most `hours` old. Sources that give only a day
    are compared by day (24 hours = today or yesterday). Unknown dates are False.
    """
    now = now or datetime.now().astimezone()
    text = (posted or "").strip()
    try:
        if text.isdigit():  # Lever: milliseconds since 1970
            when = datetime.fromtimestamp(int(text) / 1000, timezone.utc)
        elif text[:1].isalpha():  # Amazon: "November 16, 2026"
            when = datetime.strptime(text, "%B %d, %Y")
        else:
            when = datetime.fromisoformat(text)
    except (ValueError, OverflowError, OSError):
        return False
    if (when.hour, when.minute, when.second) == (0, 0, 0):
        return when.date() >= (now - timedelta(hours=hours)).date()
    return now - when.astimezone() <= timedelta(hours=hours)


def send_daily_alerts(notifier: Notifier):
    """
    Alert the best-scoring jobs found today, at most DAILY_ALERT_LIMIT per day.
    Anything older is dropped from the queue and stays visible on the dashboard.
    A failed channel is tried again only by a later scan on the same day.
    """
    today = date.today()
    sent = count_alerted_on(today.isoformat())
    ready = notifier.channels()
    down: set = set()
    for row in get_pending_alerts():  # best score first
        key = row["dedupe_key"]
        if local_day(row["discovered_at"]) != today:
            set_pending_alerts(key, [])
            continue
        pending = row["pending_alerts"].split(",")
        attempt = [c for c in pending if c in ready and c not in down]
        if not attempt or (not row["alerted_on"] and sent >= DAILY_ALERT_LIMIT):
            continue
        job = JobListing(
            id=row["job_id"], company=row["company"], title=row["title"],
            location=row["location"] or "", url=row["url"], posted_date=row["posted_date"],
            score=row["score"],
            matched_skills=[s for s in (row["matched_skills"] or "").split(", ") if s]
        )
        failed = notifier.send_alert(job, attempt)
        down.update(failed)
        set_pending_alerts(key, [c for c in pending if c not in attempt or c in failed])
        if len(failed) < len(attempt):
            sent += not row["alerted_on"]
            mark_alerted(key, today.isoformat())


def rescreen(apply: bool = False) -> list:
    """Find 'new' jobs that the current title and location rules reject; archive them if apply."""
    jobs, _ = get_jobs_filtered(status="new", min_score=0, limit=-1)
    rejected = [(job, reason) for job in jobs
                if (reason := filter_reason(job["title"], job["location"] or ""))]
    if apply:
        for job, _reason in rejected:
            update_job_status(job["dedupe_key"], "archived")
    return rejected


def report_health():
    problems = get_health_problems()
    if not problems:
        return
    table = Table(title="⚠️ Sources needing attention", show_header=True)
    for column in ("Company", "Status", "Detail"):
        table.add_column(column)
    for p in problems:
        detail = p["error"] or "Returned no jobs"
        if p["last_count"]:
            detail += f" (last good scan: {p['last_count']} jobs)"
        table.add_row(p["company"], p["status"], escape(detail))
    console.print(table)


def run_monitoring_cycle(config: dict, query: str = "Java", location: str = "India",
                         max_age_hours: int = None):
    notifier = Notifier(config)
    min_score = config.get("min_relevance_score", 40.0)

    adapters = [
        AmazonAdapter(),
        QualcommAdapter(),
        PhonePeAdapter(),
        OracleAdapter(),
        AdobeAdapter(),
        MicrosoftAdapter()
    ]

    # Add dynamic Greenhouse companies from config
    for gh in config.get("greenhouse_companies", []):
        adapters.append(GenericGreenhouseAdapter(gh["name"], gh["token"]))

    # Add dynamic Lever companies from config
    for lev in config.get("lever_companies", []):
        adapters.append(GenericLeverAdapter(lev["name"], lev["token"]))

    # Add dynamic Ashby companies from config
    for ash in config.get("ashby_companies", []):
        adapters.append(GenericAshbyAdapter(ash["name"], ash["token"]))

    console.rule("[bold cyan]Job Radar Monitoring Cycle Starting[/bold cyan]")
    console.print(f"[yellow]Target Query:[/yellow] [bold]{query}[/bold] | [yellow]Location:[/yellow] [bold]{location}[/bold] | [yellow]Adapters Active:[/yellow] [bold]{len(adapters)}[/bold]")

    total_discovered = 0
    new_matched_jobs = []
    candidate_years = config.get("candidate", {}).get("years_of_experience")

    for adapter in adapters:
        console.print(f"\n[cyan]🔍 Checking {adapter.company_name}...[/cyan]")
        try:
            jobs = adapter.fetch_jobs(query=query, location=location)
            console.print(f"  └─ Fetched {len(jobs)} active postings.")
            total_discovered += len(jobs)

            for job in jobs:
                score, matched_skills, match_reason = score_job(
                    job, config.get("positive_keywords"), candidate_years)
                job.score = score
                job.matched_skills = matched_skills
                job.match_reason = match_reason
                job.tags = matched_skills

                # Only store and alert if the job meets the minimum relevance score
                if score >= min_score:
                    # Older postings are stored without an alert, so they are not fetched again
                    recent = max_age_hours is None or posted_within(job.posted_date, max_age_hours)
                    if save_job(job, pending_alerts=notifier.channels() if recent else []) and recent:
                        new_matched_jobs.append(job)

            closed = track_presence(
                adapter.company_name, [j.dedupe_key for j in jobs], adapter.full_board)
            if closed:
                console.print(f"  └─ Closed {closed} postings no longer on the board.")
            record_health(adapter.company_name, fetched=len(jobs))
        except Exception as e:
            console.print(f"  [red]❌ Failed fetching from {adapter.company_name}: {escape(str(e))}[/red]")
            record_health(adapter.company_name, error=str(e)[:300] or type(e).__name__)

    # Alerts go out after every board is read, so the daily limit picks the best of all of them
    send_daily_alerts(notifier)

    # Display Results in a Beautiful Table
    table = Table(title=f"🎯 Relevant Java Backend Jobs Found (Min Score: {min_score})", show_header=True, header_style="bold magenta")
    table.add_column("Company", style="cyan", width=12)
    table.add_column("Role Title", style="bold white", width=28)
    table.add_column("Location", style="green", width=18)
    table.add_column("Matched Skills & Team", style="yellow", width=36)
    table.add_column("Score", justify="right", style="bold green", width=7)
    table.add_column("Apply Link", style="blue")

    for job in sorted(new_matched_jobs, key=lambda x: x.score, reverse=True):
        table.add_row(
            job.company,
            job.title[:27],
            job.location[:18] if job.location else "N/A",
            (job.match_reason or "N/A")[:35],
            f"{job.score:.0f}",
            job.url
        )

    if new_matched_jobs:
        console.print("\n")
        console.print(table)
        console.print(f"\n[bold green]✅ Discovered {len(new_matched_jobs)} new high-relevance openings![/bold green]")
    else:
        console.print(f"\n[bold yellow]ℹ️ Cycle completed. {total_discovered} jobs examined; no new postings met the threshold or all were previously seen.[/bold yellow]")

    report_health()


def log_to_file(path: Path):
    """Append output to path, keeping one older file once it passes 1 MB."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > 1_000_000:
        path.replace(path.with_name(path.name + ".old"))
    # pythonw has no console, so both streams must point at the file
    sys.stdout = sys.stderr = open(path, "a", encoding="utf-8", buffering=1)
    print(f"\n===== {datetime.now():%Y-%m-%d %H:%M} =====")


def main():
    parser = argparse.ArgumentParser(description="Job Radar - Direct Career Portal Monitor")
    parser.add_argument("--query", type=str, default="Java", help="Search keyword (default: Java)")
    parser.add_argument("--location", type=str, default="India", help="Search location (default: India)")
    parser.add_argument("--loop", type=int, default=0, help="Interval in minutes to loop (0 for single run)")
    parser.add_argument("--rescreen", action="store_true", help="List stored 'new' jobs the current rules reject")
    parser.add_argument("--apply", action="store_true", help="With --rescreen, archive those jobs")
    parser.add_argument("--log", type=str, help="Write all output to this file (used by the scheduled task)")
    parser.add_argument("--max-age-hours", type=int,
                        help="Only alert on jobs posted this recently (used by the GitHub scan)")
    args = parser.parse_args()
    if args.log:
        log_to_file(Path(args.log))

    init_db()
    if args.rescreen:
        rejected = rescreen(apply=args.apply)
        for job, reason in rejected:
            console.print(escape(f"{job['company']}: {job['title']} | {reason}"))
        action = "Archived" if args.apply else "Would archive (add --apply)"
        console.print(f"\n[bold]{action}: {len(rejected)} jobs[/bold]")
        return
    config = load_config()

    if args.loop > 0:
        console.print(f"[bold green]Starting Job Radar Daemon (running every {args.loop} minutes)...[/bold green]")
        while True:
            run_monitoring_cycle(config, args.query, args.location, args.max_age_hours)
            console.print(f"\nSleeping for {args.loop} minutes. Press Ctrl+C to stop.")
            time.sleep(args.loop * 60)
    else:
        run_monitoring_cycle(config, args.query, args.location, args.max_age_hours)


if __name__ == "__main__":
    main()
