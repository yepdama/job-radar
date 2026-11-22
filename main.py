import json
import time
import argparse
from pathlib import Path
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

from db import init_db, save_job
from matcher import score_job
from notifier import Notifier
from adapters import (
    AmazonAdapter,
    QualcommAdapter,
    PhonePeAdapter,
    OracleAdapter,
    AdobeAdapter,
    MicrosoftAdapter,
    GenericGreenhouseAdapter,
    GenericLeverAdapter
)

console = Console()
BASE_DIR = Path(__file__).parent
CONFIG_PATH = BASE_DIR / "config.json"
load_dotenv(BASE_DIR / ".env")


def load_config() -> dict:
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def run_monitoring_cycle(config: dict, query: str = "Java", location: str = "India"):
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

    console.rule("[bold cyan]Job Radar Monitoring Cycle Starting[/bold cyan]")
    console.print(f"[yellow]Target Query:[/yellow] [bold]{query}[/bold] | [yellow]Location:[/yellow] [bold]{location}[/bold] | [yellow]Adapters Active:[/yellow] [bold]{len(adapters)}[/bold]")

    total_discovered = 0
    new_matched_jobs = []

    for adapter in adapters:
        console.print(f"\n[cyan]🔍 Checking {adapter.company_name}...[/cyan]")
        try:
            jobs = adapter.fetch_jobs(query=query, location=location)
            console.print(f"  └─ Fetched {len(jobs)} active postings.")
            total_discovered += len(jobs)

            for job in jobs:
                score, matched_skills, match_reason = score_job(job, config.get("positive_keywords"))
                job.score = score
                job.matched_skills = matched_skills
                job.match_reason = match_reason
                job.tags = matched_skills

                # Only store and alert if the job meets the minimum relevance score
                if score >= min_score:
                    is_new = save_job(job)
                    if is_new:
                        new_matched_jobs.append(job)
                        notifier.send_alert(job)
        except Exception as e:
            console.print(f"  [red]❌ Failed fetching from {adapter.company_name}: {e}[/red]")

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


def main():
    parser = argparse.ArgumentParser(description="Job Radar - Direct Career Portal Monitor")
    parser.add_argument("--query", type=str, default="Java", help="Search keyword (default: Java)")
    parser.add_argument("--location", type=str, default="India", help="Search location (default: India)")
    parser.add_argument("--loop", type=int, default=0, help="Interval in minutes to loop (0 for single run)")
    args = parser.parse_args()

    init_db()
    config = load_config()

    if args.loop > 0:
        console.print(f"[bold green]Starting Job Radar Daemon (running every {args.loop} minutes)...[/bold green]")
        while True:
            run_monitoring_cycle(config, query=args.query, location=args.location)
            console.print(f"\nSleeping for {args.loop} minutes. Press Ctrl+C to stop.")
            time.sleep(args.loop * 60)
    else:
        run_monitoring_cycle(config, query=args.query, location=args.location)


if __name__ == "__main__":
    main()
