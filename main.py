"""Job Finding Agent — Windows terminal app."""
from __future__ import annotations
import os
import sys
import subprocess
import webbrowser
from pathlib import Path

from config import ROOT, REPORT_OUTPUT_DIR, india_jobs_enabled
from client_config import CLIENTS, CANDIDATE_ROLES
from modules.env_loader import load_env
from modules.job_agent import (
    discover_jobs, list_candidate_jobs, update_job, generate_application_pack,
    source_status, JOBS_CSV, source_family, add_manual_lead,
)
from modules.manual_import import suggest_emails_in_post
from modules.resume_customizer import tailor_resume
from modules.imap_reply_detector import check_replies
from modules.gmail_sender import send_test_email_to_self
from modules.email_apply import prepare_attachment, send_application, check_ready, manual_job
from modules.search_links import job_board_links, recruiter_links, open_links

load_env()

try:
    from rich.console import Console
    from rich.table import Table
    from rich.panel import Panel
    console = Console()
    def say(text=""):
        console.print(text)
except ImportError:
    console = None
    def say(text=""):
        print(text)


def pause():
    input("\nPress Enter to return to the menu...")


def menu() -> None:
    lines = [
        "1. View candidate profile                    2. Job Finder (AUTO SEARCH)",
        "3. Review & rank discovered jobs             4. Tailor resume for a selected job",
        "5. Prepare application & open official page  6. Gmail reply detection (read-only)",
        "7. Job-board links + find recruiters         8. System health check",
        "9. Gmail SMTP self-test (to yourself only)   10. Open HTML dashboard (local browser)",
        "11. APPLY BY EMAIL (pick a job, or ALL)      12. EMAIL ANY RECRUITER you found",
        "13. Exit",
    ]
    say("")
    if console:
        console.print(Panel.fit(
            "[bold cyan]JOB FINDING AGENT[/bold cyan]\n"
            "Public job APIs | US + worldwide remote roles | Resume tailoring | Email applications",
            border_style="cyan"))
        for line in lines:
            say(line)
    else:
        say("=" * 110)
        say("JOB FINDING AGENT")
        say("Public job APIs | US + worldwide remote roles | Resume tailoring | Email applications")
        say("=" * 110)
        for line in lines: say(line)
        say("=" * 110)


def choose_candidate() -> tuple[str, dict] | None:
    keys = list(CLIENTS)
    say("")
    for i, key in enumerate(keys, 1):
        c = CLIENTS[key]
        label = c["name"] + (" [FICTIONAL DEMO ONLY]" if c.get("demo_only") else "")
        say(f"{i}. {key} - {label}")
    raw = input(f"Choose candidate number (1-{len(keys)}): ").strip()
    if not raw.isdigit() or not 1 <= int(raw) <= len(keys):
        say("Invalid candidate selection.")
        return None
    key = keys[int(raw) - 1]
    return key, CLIENTS[key]


def role_config(candidate: dict) -> dict:
    key = candidate.get("role_config", "")
    return CANDIDATE_ROLES.get(key, {"primary_role": candidate.get("primary_role", "Software Developer"), "search_roles": [candidate.get("primary_role", "Software Developer")]})


def show_profile() -> None:
    selected = choose_candidate()
    if not selected: return
    _, c = selected
    say(f"\nName: {c['name']}")
    say(f"Location: {c.get('location', 'Not provided')}")
    cfg = role_config(c)
    say(f"Configured roles: {', '.join(cfg.get('search_roles', []))}")
    for key, group in cfg.get("role_groups", {}).items():
        say(f"Role group {key}: {group['label']}")
    say(f"Verified skills: {', '.join(c.get('verified_skills', []))}")
    say(f"Experience level: {c.get('experience_level', 'Not stated')}")
    say(f"Work authorization: {c.get('work_authorization', 'Not verified')}")
    say("The agent keeps your actual location unchanged and flags any country-specific eligibility requirements.")


def select_search_scope() -> tuple[tuple[str, ...], bool] | None:
    """(markets, remote_only). India-located jobs are off unless INCLUDE_INDIA_JOBS=1 is set in .env."""
    if india_jobs_enabled():
        markets = select_search_markets()
        return (markets, False) if markets else None
    say("\nSEARCH SCOPE")
    say("1. United States jobs + worldwide remote jobs (recommended)")
    say("2. Remote jobs only (worldwide remote + US remote)")
    raw = input("Choose scope (1-2) [1]: ").strip() or "1"
    if raw == "1": return ("US",), False
    if raw == "2": return ("US",), True
    say("Invalid scope selection."); return None


def select_search_markets() -> tuple[str, ...] | None:
    say("\nSEARCH MARKET")
    say("1. India only")
    say("2. United States only")
    say("3. India + United States")
    raw = input("Choose market (1-3) [3]: ").strip() or "3"
    mapping = {"1": ("IN",), "2": ("US",), "3": ("IN", "US")}
    if raw not in mapping:
        say("Invalid market selection.")
        return None
    return mapping[raw]


def select_role_groups(candidate: dict) -> dict:
    base = role_config(candidate).copy()
    groups = base.get("role_groups", {})
    if not groups or candidate.get("demo_only"):
        return base
    say("\nCHOOSE JOB ROLES")
    for key, group in groups.items():
        say(f"{key}. {group['label']}")
    say("4. All three role groups")
    say("Recommended for your current verified skills: 1,2")
    raw = input("Select role groups (e.g. 1,2 or 3; 4=all) [1,2]: ").strip() or "1,2"
    if raw == "4":
        selected_keys = list(groups)
    else:
        selected_keys = list(dict.fromkeys(x.strip() for x in raw.split(",") if x.strip()))
        if not selected_keys or any(key not in groups for key in selected_keys):
            say("Invalid role-group selection. Using recommended groups 1 and 2.")
            selected_keys = [key for key in ("1", "2") if key in groups]
    selected_roles, selected_terms = [], []
    for key in selected_keys:
        selected_roles.extend(groups[key].get("search_roles", []))
        selected_terms.extend(groups[key].get("search_terms", []))
    base["search_roles"] = list(dict.fromkeys(selected_roles))
    base["search_terms"] = list(dict.fromkeys(selected_terms))
    base["selected_group_labels"] = [groups[key]["label"] for key in selected_keys]
    say("Selected: " + ", ".join(base["selected_group_labels"]))
    return base


def search_agent() -> None:
    selected = choose_candidate()
    if not selected: return
    _, candidate = selected
    if candidate.get("demo_only"):
        say("This is a fictional QA profile. Search results may be used for testing only; no real applications or outreach are allowed.")
    scope = select_search_scope()
    if scope is None: return
    markets, remote_only = scope
    selected_role_cfg = select_role_groups(candidate)
    raw_age = input("Maximum job age in days [30]: ").strip()
    if raw_age and not raw_age.isdigit():
        say("Enter a whole number of days."); return
    max_age = int(raw_age) if raw_age else 30
    if not 1 <= max_age <= 180:
        say("Age filter must be between 1 and 180 days."); return
    if remote_only: market_label = "remote jobs only"
    elif india_jobs_enabled(): market_label = "India + United States" if len(markets) == 2 else ("India" if markets[0] == "IN" else "United States")
    else: market_label = "United States + worldwide remote"
    say(f"\nAgent starting public-source search for: {market_label}")
    say("Sources: Remote OK, Remotive, Himalayas, Jobicy and Hacker News 'Who is hiring'; Jooble, JSearch, Adzuna and USAJOBS join when their keys are in .env.")
    result = discover_jobs(candidate, selected_role_cfg, max_age_days=max_age, markets=markets, remote_only=remote_only)
    say(f"\nSearch complete. Raw listings checked: {result['fetched']}")
    say(f"Role matches: {result['matched']} | Newly saved: {result['added']} | Refreshed: {result['updated']}")
    if result.get("by_market"):
        say("Market breakdown: " + " | ".join(f"{k}: {v}" for k, v in result["by_market"].items()))
    for line in result["source_messages"]: say("• " + line)
    for error in result["errors"]: say("SOURCE WARNING: " + error)
    say(f"Saved results: {result['database']}")
    say("Recruiter emails are shown only when explicitly published as a contact route. No addresses are guessed.")
    if "US" in markets:
        say("US roles may require US residence, work authorization or sponsorship eligibility; check each listing before applying.")
    if result["matched"]:
        say("\nTop matches:")
        for i, row in enumerate(sorted(result["jobs"], key=lambda x: int(x['match_score']), reverse=True)[:10], 1):
            mail = f" ✉ {row['public_contact_email']}" if row.get("public_contact_email") else ""
            say(f"{i}. [{row['match_score']}/100] {row['title']} — {row['company']} | {row['market']} | {source_family(row['source'])}{mail}")
        with_email = [r for r in result["jobs"] if r.get("public_contact_email")]
        say(f"\nJobs that publish a contact email: {len(with_email)}  (email them with Option 11)")
        for row in sorted(with_email, key=lambda x: int(x['match_score']), reverse=True)[:15]:
            say(f"   ✉ [{row['match_score']}/100] {row['title']} — {row['company']} -> {row['public_contact_email']}  ({source_family(row['source'])})")
        if not with_email:
            say("   None this time. Option 7 shows how to find recruiters, and you can add a hiring post you found in Option 7 -> 3.")
    else:
        say("No relevant roles passed the selected market, title, and freshness filters. Try widening the role groups or date range; do not weaken eligibility checks.")

def review_jobs() -> None:
    selected = choose_candidate()
    if not selected: return
    _, candidate = selected
    jobs = list_candidate_jobs(candidate["name"])
    if not jobs:
        say("No search results yet. Run Option 2 first."); return
    if input(f"Show only jobs that have a contact email ({sum(bool(j.get('public_contact_email')) for j in jobs)} of {len(jobs)})? [y/N]: ").strip().lower() == "y":
        jobs = [j for j in jobs if j.get("public_contact_email")]
        if not jobs:
            say("None of the saved jobs publish an email yet. See Option 7."); return
    say(f"\nSaved job listings for {candidate['name']}: {len(jobs)}")
    if console:
        table = Table(show_lines=True)
        for col in ("#", "Score", "Role", "Company", "Market", "Location", "Type", "Source", "Email", "Status"):
            table.add_column(col)
        for i, j in enumerate(jobs[:60], 1):
            table.add_row(str(i), j.get("match_score", "0"), j.get("title", ""), j.get("company", ""), j.get("market", ""), j.get("location", ""), j.get("employment_type", ""), source_family(j.get("source", "")), "✉" if j.get("public_contact_email") else "", j.get("status", "NEW"))
        console.print(table)
    else:
        for i, j in enumerate(jobs[:60], 1):
            say(f"{i}. [{j.get('match_score')}/100] {j.get('title')} — {j.get('company')} | {j.get('market','')} | {j.get('location')} | {j.get('employment_type')} | {j.get('status')}")
    raw = input("Select a job number for details (Enter to return): ").strip()
    if not raw: return
    if not raw.isdigit() or not 1 <= int(raw) <= min(60, len(jobs)):
        say("Invalid selection."); return
    job = jobs[int(raw)-1]
    say("\n" + "="*72)
    for key, label in [("title","Role"),("company","Company"),("market","Market"),("location","Location"),("eligibility_note","Eligibility check"),("employment_type","Employment"),("source","Source"),("date_posted","Date posted"),("match_score","Match score"),("match_reasons","Why it matched"),("recruiter_name","Recruiter/contact name"),("public_contact_email","Published contact email"),("source_url","Original job listing"),("application_url","Application page")]:
        say(f"{label}: {job.get(key) or 'Not listed'}")
    if job.get("contact_evidence"):
        say("Contact evidence: " + job["contact_evidence"])
    say("\nJob description (excerpt):")
    say((job.get("description") or "No description supplied")[:1800])
    say("\nChoose review status: 1=APPROVED_TO_APPLY, 2=SKIPPED, 3=NEW/UNREVIEWED")
    status = input("Status [Enter keeps current]: ").strip()
    mapping = {"1":"APPROVED_TO_APPLY", "2":"SKIPPED", "3":"NEW"}
    if status in mapping:
        update_job(job["job_id"], status=mapping[status])
        say("Review status saved.")


def select_job_for_candidate() -> tuple[dict, dict] | None:
    selected = choose_candidate()
    if not selected: return None
    _, candidate = selected
    jobs = list_candidate_jobs(candidate["name"])
    if not jobs:
        say("No saved jobs. Run Option 2 first."); return None
    for i, job in enumerate(jobs[:100], 1):
        say(f"{i}. [{job.get('match_score')}/100] {job.get('title')} — {job.get('company')} | {job.get('location')} | {job.get('status')}")
    raw = input(f"Choose job number (1-{min(100,len(jobs))}): ").strip()
    if not raw.isdigit() or not 1 <= int(raw) <= min(100, len(jobs)):
        say("Invalid selection."); return None
    return candidate, jobs[int(raw)-1]


def tailor_selected_resume() -> None:
    pair = select_job_for_candidate()
    if not pair: return
    candidate, job = pair
    if candidate.get("demo_only"):
        say("Fictional demo profile: resume tailoring is demo-only. Do not use it for real applications.")
    defaults = candidate.get("resume_candidates", [])
    default = next((p for p in defaults if (ROOT / p).is_file()), "")
    if not default:
        say("No resume found in the configured candidate folder."); return
    raw = input(f"Resume path [Enter for {default}]: ").strip().strip('"')
    resume_path = Path(raw).expanduser() if raw else ROOT / default
    if not resume_path.is_absolute(): resume_path = ROOT / resume_path
    if not resume_path.is_file(): say(f"Resume not found: {resume_path}"); return
    jd = (job.get("description") or "").strip()
    if len(jd) < 40:
        say("This source did not provide enough job-description text to tailor reliably. Open the job page and review it manually."); return
    try:
        result = tailor_resume(resume_path, jd, candidate)
        say(f"\nResume tailored for: {job.get('title')} at {job.get('company')}")
        say(f"DOCX: {result['docx']}")
        if result.get("pdf"): say(f"PDF: {result['pdf']}")
        say(f"Matched verified skills: {', '.join(result.get('matched_skills', [])) or 'No exact matches'}")
        say("Review every line before submitting. Original resume remains unchanged.")
    except Exception as exc:
        say(f"Resume customization failed: {type(exc).__name__}: {exc}")


def prepare_application() -> None:
    pair = select_job_for_candidate()
    if not pair: return
    candidate, job = pair
    if job.get("status") == "SKIPPED":
        say("This listing is marked SKIPPED. Review it first before preparing an application."); return
    if candidate.get("demo_only"):
        say("Fictional demo profiles are blocked from real application workflows."); return
    path = generate_application_pack(job, candidate)
    say(f"Cover letter generated: {path}")
    say(f"Official source: {job.get('source_url')}")
    say(f"Application page: {job.get('application_url')}")
    say("The agent prepares application materials but does not submit forms or claim work authorization.")
    answer = input("Open the official application page in your browser now? [y/N]: ").strip().lower()
    if answer == "y":
        url = job.get("application_url") or job.get("source_url")
        if url and url.startswith("https://"):
            webbrowser.open(url)
            say("Opened the job's application page. Review the details and submit yourself.")
        else:
            say("No safe HTTPS application URL was available.")


def _preview_and_send(candidate: dict, job: dict) -> None:
    reason = check_ready(candidate, job)
    if reason:
        say(reason); return
    if job.get("market") == "US" or "US" in str(job.get("eligibility_note", "")):
        say("NOTE: US role. Make sure you are eligible to work there; the email claims no work authorization.")
    say("\nPreparing CV and email (your original CV is never modified)...")
    prepared = prepare_attachment(candidate, job)
    say(prepared["note"])
    ok, text = send_application(candidate, job, prepared, dry_run=True)
    say("\n" + text)
    if not ok: return
    if input("\nType SEND to email this application now (anything else cancels): ").strip() != "SEND":
        say("Cancelled. Nothing was sent."); return
    ok, text = send_application(candidate, job, prepared, dry_run=False)
    say(text if ok else "NOT SENT: " + text)


def _real_candidate() -> dict | None:
    selected = choose_candidate()
    if not selected: return None
    _, candidate = selected
    if candidate.get("demo_only"):
        say("Fictional demo profiles cannot send real email."); return None
    return candidate


def apply_by_email() -> None:
    """Pick any saved job. If the post has no published email, you may type one you found yourself."""
    candidate = _real_candidate()
    if not candidate: return
    jobs = [j for j in list_candidate_jobs(candidate["name"]) if j.get("status") not in ("SKIPPED", "APPLIED_EMAIL")]
    if not jobs:
        say("No open saved jobs. Run Option 2 first."); return
    jobs.sort(key=lambda j: 0 if j.get("public_contact_email") else 1)   # jobs you can email right now come first
    shown = jobs[:50]
    for i, j in enumerate(shown, 1):
        tag = ("✉ " + j["public_contact_email"]) if j.get("public_contact_email") else "(no email in post)"
        say(f"{i}. [{j.get('match_score')}/100] {j.get('title')} — {j.get('company')} | {j.get('market')} | {tag} | {j.get('status')}")
    raw = input(f"Choose job number (1-{len(shown)}), or type ALL to email every approved job that has a contact email: ").strip()
    if raw.upper() == "ALL":
        apply_all_approved(candidate); return
    if not raw.isdigit() or not 1 <= int(raw) <= len(shown):
        say("Invalid selection."); return
    job = dict(shown[int(raw) - 1])
    if not job.get("public_contact_email"):
        say(f"\nThis post does not publish an email. Apply on the official page: {job.get('application_url') or job.get('source_url')}")
        typed = input("If you found a recruiter/HR email for this job yourself, type it (Enter to cancel): ").strip()
        if not typed:
            say("Cancelled."); return
        job["public_contact_email"] = typed
        job["contact_evidence"] = "Email entered by the candidate (found outside this post)"
    _preview_and_send(candidate, job)


def apply_manual() -> None:
    """Email ANY job you found yourself: you give the recruiter email from the posting."""
    candidate = _real_candidate()
    if not candidate: return
    say("\nEmail a recruiter/HR address that appears in a job post you found (LinkedIn, Naukri, company page...).")
    to = input("Recruiter / HR email: ").strip()
    title = input("Job title (e.g. Junior Python Developer): ").strip()
    if not to or not title:
        say("Email and job title are required."); return
    company = input("Company [optional]: ").strip()
    rname = input("Recruiter name [optional]: ").strip()
    say("Paste the job description, then type END on a new line (or just type END to skip):")
    lines = []
    while True:
        line = input()
        if line.strip().upper() == "END": break
        lines.append(line)
    _preview_and_send(candidate, manual_job(candidate, to_email=to, title=title, company=company,
                                            recruiter_name=rname, description="\n".join(lines)))


def apply_all_approved(candidate: dict | None = None) -> None:
    """Send to every job you marked APPROVED_TO_APPLY (Option 3) that has a published contact email."""
    candidate = candidate or _real_candidate()
    if not candidate: return
    ready = [j for j in list_candidate_jobs(candidate["name"], status="APPROVED_TO_APPLY")
             if j.get("public_contact_email") and check_ready(candidate, j) is None]
    if not ready:
        say("No approved jobs with a contact email are waiting. Approve jobs in Option 3 (or here), and use Option 7 to find recruiter contacts."); return
    for i, j in enumerate(ready, 1):
        say(f"{i}. {j.get('title')} — {j.get('company')} -> {j.get('public_contact_email')}")
    say("\nEach email gets its own role-matched, tailored CV attached.")
    if input(f"Type SEND ALL to email these {len(ready)} application(s): ").strip() != "SEND ALL":
        say("Cancelled. Nothing was sent."); return
    for j in ready:
        prepared = prepare_attachment(candidate, j)
        ok, text = send_application(candidate, j, prepared, dry_run=False)
        say(f"{'SENT' if ok else 'NOT SENT'}: {j.get('title')} — {j.get('company')}: {text.splitlines()[0]}")
        if not ok and "limit" in text.lower():
            break


def _open_menu(links: list[tuple[str, str]]) -> None:
    for i, (label, _url) in enumerate(links, 1):
        say(f"{i}. {label}")
    raw = input("\nType numbers to open in your browser (e.g. 1,3), A for all, or Enter to skip: ").strip().lower()
    if not raw: return
    if raw == "a":
        chosen = [u for _, u in links]
    else:
        idx = [x.strip() for x in raw.split(",") if x.strip().isdigit()]
        chosen = [links[int(i) - 1][1] for i in idx if 1 <= int(i) <= len(links)]
    if not chosen:
        say("Nothing selected."); return
    if len(chosen) > 8 and input(f"Open {len(chosen)} browser tabs? [y/N]: ").strip().lower() != "y":
        say("Cancelled."); return
    say(f"Opened {open_links(chosen)} page(s). You may need to log in to the site yourself.")


def job_links_menu() -> None:
    say("\n1. Search links for my roles (LinkedIn, Indeed, Naukri, Foundit, hiring posts)")
    say("2. Find recruiters / HR for one of my saved jobs")
    say("3. Add a hiring post I found (paste it; I pull out the email and save it as a lead)")
    choice = input("Choose (1-3): ").strip()
    if choice == "1":
        candidate = _real_candidate()
        if not candidate: return
        scope = select_search_scope()
        if scope is None: return
        markets, remote_only = scope
        link_markets = ["REMOTE"] if remote_only else list(markets) + ([] if india_jobs_enabled() else ["REMOTE"])
        cfg = select_role_groups(candidate)
        terms = list(dict.fromkeys(cfg.get("search_terms") or cfg.get("search_roles") or ["python developer"]))[:3]
        links: list[tuple[str, str]] = []
        for term in terms:
            for label, url in job_board_links(term, link_markets):
                links.append((f"{term} — {label}", url))
        say("\nThese open normal search pages in YOUR browser. The agent never logs in or scrapes anything.")
        say("'hiring posts' links show recruiters who posted how to apply, sometimes with an email you can use in Option 12.\n")
        _open_menu(links)
    elif choice == "2":
        pair = select_job_for_candidate()
        if not pair: return
        _, job = pair
        say(f"\nLooking for people who hire for: {job.get('title')} at {job.get('company')}")
        _open_menu(recruiter_links(job.get("company", ""), job.get("title", "")))
        say("\nTips: send a short LinkedIn connection note to a recruiter, then apply on the official page (Option 5).")
        say("If you find an email posted publicly, use Option 11 (type it when asked) or Option 12. The agent never guesses emails.")
    elif choice == "3":
        add_lead_from_post()
    else:
        say("Invalid choice.")


def add_lead_from_post() -> None:
    """Paste a public hiring post (LinkedIn etc.). The email in it becomes a saved lead you can email."""
    candidate = _real_candidate()
    if not candidate: return
    say("\nPaste the hiring post text, then type END on its own line:")
    lines = []
    while True:
        line = input()
        if line.strip().upper() == "END": break
        lines.append(line)
    text = "\n".join(lines).strip()
    if len(text) < 20:
        say("Nothing pasted."); return
    emails = suggest_emails_in_post(text)
    if not emails:
        say("No email address found in that text. Apply on the official page (Option 5), or look for the recruiter (Option 7 -> 2)."); return
    email = emails[0]
    if len(emails) > 1:
        for i, e in enumerate(emails, 1): say(f"{i}. {e}")
        pick = input(f"Which address is for applications? (1-{len(emails)}): ").strip()
        if not pick.isdigit() or not 1 <= int(pick) <= len(emails):
            say("Invalid selection."); return
        email = emails[int(pick) - 1]
    else:
        say(f"Found: {email}")
    url = input("Link to the post, starting with https:// (Enter to skip): ").strip()
    if url and not url.startswith("https://"):
        say("That link does not start with https://, so it was not saved."); url = ""
    title = input("Job title (e.g. Junior Python Developer): ").strip()
    if not title:
        say("A job title is required."); return
    company = input("Company [optional]: ").strip()
    location = input("Location [optional, e.g. Remote, Worldwide]: ").strip()
    row = add_manual_lead(candidate, title=title, company=company, email=email, post_url=url, text=text, location=location)
    say(f"Saved as a lead ({row['match_score']}/100). It now appears in Option 3, Option 11 and the dashboard's 'Ready to email' tab.")
    if input("Email this lead now? [y/N]: ").strip().lower() == "y":
        _preview_and_send(candidate, row)


def replies_menu() -> None:
    try:
        result = check_replies()
        say(f"Gmail inbox checked read-only. Messages scanned: {result.get('scanned', 0)}; matching replies: {result.get('matched', 0)}.")
        if result.get("senders"): say("Reply senders: " + ", ".join(result["senders"]))
    except Exception as exc:
        say(f"Gmail reply check failed: {type(exc).__name__}: {exc}")


def open_html_dashboard() -> None:
    script = ROOT / "dashboard_server.py"
    if not script.is_file():
        say("Dashboard server file is missing. Re-extract the complete project ZIP.")
        return
    try:
        subprocess.Popen([sys.executable, str(script)], cwd=str(ROOT),
                         creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        say("Starting your local HTML dashboard at http://127.0.0.1:8765")
        say("Keep the dashboard server window open while viewing the page.")
    except Exception as exc:
        say(f"Could not start dashboard: {type(exc).__name__}: {exc}")


def system_health() -> None:
    try:
        from modules.healthcheck import print_healthcheck
        print_healthcheck()
    except Exception as exc:
        say(f"Health check could not run: {exc}")
    say("\nJob-source configuration:")
    for line in source_status(): say("• " + line)


def gmail_self_test() -> None:
    say("This sends one test email only to the configured GMAIL_EMAIL inbox. It does not contact recruiters.")
    confirm = input("Type SEND to email the test to yourself: ").strip().upper()
    if confirm not in ("SEND", "SEND TEST"): say("Cancelled."); return
    ok, message = send_test_email_to_self()
    say(message)


def main() -> None:
    actions = {
        "1": show_profile, "2": search_agent, "3": review_jobs,
        "4": tailor_selected_resume, "5": prepare_application,
        "6": replies_menu, "7": job_links_menu,
        "8": system_health, "9": gmail_self_test, "10": open_html_dashboard, "11": apply_by_email, "12": apply_manual,
    }
    while True:
        menu()
        try:
            choice = input("Select an option (1-13): ").strip()
            if choice == "13":
                say("Exiting."); break
            action = actions.get(choice)
            if action:
                action()
            else:
                say("Choose an option from 1 to 13.")
        except (KeyboardInterrupt, EOFError):
            say("\nAction cancelled; returning to the main menu.")
        except Exception as exc:
            say(f"Unexpected error: {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    import sys
    if "--check" in sys.argv:
        system_health()
        raise SystemExit(0)
    main()
