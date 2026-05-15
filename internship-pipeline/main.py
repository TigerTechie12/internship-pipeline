#!/usr/bin/env python3
"""CLI orchestrator for the internship application pipeline.

Commands:
  discover     scrape ATS APIs, filter to SDE intern roles, save to DB
  letters      generate tailored cover letters for jobs in the DB
  list         show jobs by status (discovered | letter_ready | applied | ...)
  apply        open one job in the browser assistant (pre-fills fields)
  apply-batch  walk through the top N matched jobs one at a time
  status       print summary counts
  export       dump everything to CSV
"""
from __future__ import annotations
import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn, TimeElapsedColumn
from rich.table import Table

from src import cover_letter, filter as flt, resume_parser, scrapers, tracker, assistant

load_dotenv()
console = Console()


def _load_companies(path: Path) -> list[dict]:
    data = json.loads(path.read_text())
    return data.get("companies", data) if isinstance(data, dict) else data


def _applicant_from_env(resume) -> dict:
    return {
        "name": os.environ.get("APPLICANT_NAME") or (resume.name if resume else ""),
        "email": os.environ.get("APPLICANT_EMAIL") or (resume.email if resume else ""),
        "phone": os.environ.get("APPLICANT_PHONE") or (resume.phone if resume else ""),
        "github": os.environ.get("GITHUB_URL", ""),
        "portfolio": os.environ.get("PORTFOLIO_URL", ""),
        "linkedin": os.environ.get("LINKEDIN_URL", ""),
    }


# --------------------------------------------------------------------------- discover
def cmd_discover(args):
    companies_path = Path(args.companies)
    companies = _load_companies(companies_path)
    console.print(f"[bold cyan]Scraping {len(companies)} companies…[/]")

    resume = None
    if args.resume:
        console.print(f"Parsing resume: {args.resume}")
        resume = resume_parser.parse_resume(args.resume)
        console.print(f"  Detected name: [green]{resume.name}[/]")
        console.print(f"  Detected email: [green]{resume.email}[/]")
        console.print(f"  Skills found: [green]{len(resume.all_skills)}[/] "
                      f"({', '.join(resume.all_skills[:10])}{'…' if len(resume.all_skills) > 10 else ''})")

    cfg = flt.FilterConfig(
        role_keywords=[k.strip() for k in os.environ.get("ROLE_KEYWORDS", "intern").split(",")],
        exclude_keywords=[k.strip() for k in os.environ.get("EXCLUDE_KEYWORDS", "senior,staff").split(",")],
        location_preferences=[k.strip() for k in os.environ.get("LOCATION_PREFERENCES", "").split(",") if k.strip()],
    )

    trk = tracker.Tracker(args.db)
    all_jobs: list[scrapers.Job] = []
    with Progress(
        SpinnerColumn(), TextColumn("[progress.description]{task.description}"),
        BarColumn(), TextColumn("{task.completed}/{task.total}"), TimeElapsedColumn(),
        console=console, transient=True,
    ) as progress:
        task = progress.add_task("Fetching ATS endpoints", total=len(companies))

        def progress_cb(i, total, name, n):
            progress.update(task, advance=1, description=f"[dim]{name}[/] [yellow]{n} jobs[/]")

        for job in scrapers.fetch_all(companies, progress_cb=progress_cb):
            all_jobs.append(job)

    console.print(f"\n[bold]Total raw listings:[/] {len(all_jobs)}")

    filtered = flt.filter_jobs(all_jobs, cfg,
                               applicant_skills=resume.all_skills if resume else None)
    console.print(f"[bold]After filtering for SDE intern roles:[/] {len(filtered)}")

    inserted = 0
    for j in filtered:
        score = flt.score_job(j, resume.all_skills) if resume else 0
        if trk.upsert_job(j, match_score=score):
            inserted += 1
    console.print(f"[bold green]Inserted {inserted} new jobs into DB.[/] "
                  f"(Existing jobs were left untouched.)")
    _print_status(trk)


# --------------------------------------------------------------------------- letters
def cmd_letters(args):
    if not args.resume:
        console.print("[red]--resume is required for letter generation[/]")
        sys.exit(2)
    resume = resume_parser.parse_resume(args.resume)
    github = os.environ.get("GITHUB_URL", "")
    portfolio = os.environ.get("PORTFOLIO_URL", "")
    trk = tracker.Tracker(args.db)
    rows = trk.list_jobs(status="discovered", limit=args.limit)
    if not rows:
        console.print("[yellow]No jobs in 'discovered' status. Run `discover` first.[/]")
        return

    mode_label = "Claude API" if os.environ.get("ANTHROPIC_API_KEY") and not args.no_llm else "template"
    console.print(f"[cyan]Generating {len(rows)} cover letters using [bold]{mode_label}[/]…[/]")

    with Progress(SpinnerColumn(), TextColumn("{task.description}"),
                  BarColumn(), TextColumn("{task.completed}/{task.total}"),
                  console=console) as p:
        task = p.add_task("Letters", total=len(rows))
        for r in rows:
            job = scrapers.Job(
                company=r["company"], company_slug=r["company_slug"], ats=r["ats"],
                title=r["title"], location=r["location"] or "", url=r["url"],
                description=r["description"] or "", external_id=r["external_id"],
                yc_batch=r["yc_batch"], tags=(r["tags"] or "").split(",") if r["tags"] else [],
            )
            letter, mode = cover_letter.generate(
                job, resume, github, portfolio,
                prefer_llm=not args.no_llm,
            )
            trk.attach_cover_letter(r["ats"], r["external_id"], letter, mode)
            p.update(task, advance=1, description=f"[dim]{r['company']}[/] [green]{mode}[/]")

    console.print("[bold green]Done.[/]")
    _print_status(trk)


# --------------------------------------------------------------------------- list
def cmd_list(args):
    trk = tracker.Tracker(args.db)
    rows = trk.list_jobs(status=args.status, limit=args.limit)
    if not rows:
        console.print("[yellow]Nothing to show.[/]")
        return
    t = Table(show_lines=False, header_style="bold cyan")
    t.add_column("#", style="dim")
    t.add_column("Score", justify="right")
    t.add_column("Company")
    t.add_column("Title")
    t.add_column("Location")
    t.add_column("Status")
    t.add_column("URL", style="dim")
    for i, r in enumerate(rows, 1):
        company = r["company"] + (f" (YC {r['yc_batch']})" if r["yc_batch"] else "")
        t.add_row(str(i), str(r["match_score"]), company, r["title"][:50],
                  (r["location"] or "")[:30], r["status"], r["url"][:60])
    console.print(t)


# --------------------------------------------------------------------------- apply (single)
def cmd_apply(args):
    trk = tracker.Tracker(args.db)
    rows = trk.list_jobs(status="letter_ready" if not args.any_status else None, limit=None)
    if args.id is not None:
        if args.id < 1 or args.id > len(rows):
            console.print(f"[red]Index {args.id} out of range (1..{len(rows)})[/]")
            return
        row = rows[args.id - 1]
    else:
        if not rows:
            console.print("[yellow]No letter_ready jobs. Run `letters` first.[/]")
            return
        row = rows[0]

    _walk_one(trk, row, args.resume)


# --------------------------------------------------------------------------- apply-batch
def cmd_apply_batch(args):
    trk = tracker.Tracker(args.db)
    rows = trk.list_jobs(status="letter_ready", limit=args.limit)
    if not rows:
        console.print("[yellow]No letter_ready jobs. Run `letters` first.[/]")
        return
    console.print(f"[cyan]Walking through {len(rows)} applications. "
                  "After each, press Enter to continue, type 's' to skip, 'q' to quit.[/]\n")
    for i, row in enumerate(rows, 1):
        console.print(f"\n[bold]── {i}/{len(rows)}: {row['company']} — {row['title']}[/]")
        choice = input("Open? [Enter=yes, s=skip, q=quit]: ").strip().lower()
        if choice == "q":
            break
        if choice == "s":
            continue
        _walk_one(trk, row, args.resume)


def _walk_one(trk, row, resume_path):
    applicant = _applicant_from_env(resume_parser.parse_resume(resume_path) if resume_path else None)
    console.print(f"\n[bold]Cover letter for {row['company']}:[/]\n")
    console.print(row["cover_letter"] or "(none)")
    console.print(f"\n[dim]URL: {row['url']}[/]")
    decision = input("\nOpen in browser assistant? [y/N/manual]: ").strip().lower()
    if decision == "manual":
        # Just open URL in default browser, no automation
        import webbrowser
        webbrowser.open(row["url"])
        ans = input("Mark as applied? [y/N]: ").strip().lower()
        if ans == "y":
            trk.mark_applied(row["ats"], row["external_id"])
            console.print("[green]Marked applied.[/]")
        return
    if decision != "y":
        return
    try:
        assistant.run_fill(
            url=row["url"],
            applicant=applicant,
            resume_path=resume_path or os.environ.get("RESUME_PDF_PATH", ""),
            cover_letter=row["cover_letter"],
        )
    except ImportError:
        console.print("[red]Playwright not installed. Run: pip install playwright && playwright install chromium[/]")
        return
    ans = input("Mark as applied? [y/N]: ").strip().lower()
    if ans == "y":
        trk.mark_applied(row["ats"], row["external_id"])
        console.print("[green]Marked applied.[/]")


# --------------------------------------------------------------------------- status / export
def _print_status(trk: tracker.Tracker):
    counts = trk.counts()
    if not counts:
        console.print("[dim]Tracker is empty.[/]")
        return
    t = Table(title="Pipeline status", header_style="bold magenta")
    t.add_column("Status"); t.add_column("Count", justify="right")
    for k, v in counts.items():
        t.add_row(k, str(v))
    console.print(t)


def cmd_status(args):
    _print_status(tracker.Tracker(args.db))


def cmd_export(args):
    trk = tracker.Tracker(args.db)
    n = trk.export_csv(args.out)
    console.print(f"[green]Exported {n} rows to {args.out}[/]")


# --------------------------------------------------------------------------- argparse
def build_parser():
    p = argparse.ArgumentParser(description="Internship application pipeline")
    p.add_argument("--db", default="applications.db", help="SQLite DB path")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("discover", help="Scrape ATS APIs and store filtered jobs")
    sp.add_argument("--companies", default="data/companies.json")
    sp.add_argument("--resume", help="Path to resume PDF (enables match scoring)")
    sp.set_defaults(func=cmd_discover)

    sp = sub.add_parser("letters", help="Generate cover letters for discovered jobs")
    sp.add_argument("--resume", required=True)
    sp.add_argument("--limit", type=int, default=200)
    sp.add_argument("--no-llm", action="store_true", help="Force template mode")
    sp.set_defaults(func=cmd_letters)

    sp = sub.add_parser("list", help="List jobs")
    sp.add_argument("--status", choices=["discovered", "letter_ready", "applied",
                                          "response", "rejected", "offer"])
    sp.add_argument("--limit", type=int, default=50)
    sp.set_defaults(func=cmd_list)

    sp = sub.add_parser("apply", help="Apply to a single job via browser assistant")
    sp.add_argument("--id", type=int, help="Row index from `list --status letter_ready`")
    sp.add_argument("--resume", help="Path to resume PDF (overrides .env)")
    sp.add_argument("--any-status", action="store_true")
    sp.set_defaults(func=cmd_apply)

    sp = sub.add_parser("apply-batch", help="Walk through every letter_ready job")
    sp.add_argument("--resume")
    sp.add_argument("--limit", type=int, default=200)
    sp.set_defaults(func=cmd_apply_batch)

    sp = sub.add_parser("status", help="Show pipeline counts")
    sp.set_defaults(func=cmd_status)

    sp = sub.add_parser("export", help="Export the DB to CSV")
    sp.add_argument("--out", default="applications.csv")
    sp.set_defaults(func=cmd_export)

    return p


if __name__ == "__main__":
    args = build_parser().parse_args()
    args.func(args)
