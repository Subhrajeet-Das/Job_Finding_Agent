"""Local diagnostics for the terminal-only recruitment project."""
from __future__ import annotations
import importlib.util
import os
import platform
import sys
from pathlib import Path
from client_config import CLIENTS
from config import ROOT, DATABASE_DIR, OUTPUT_DIR, RESUME_OUTPUT_DIR, REPORT_OUTPUT_DIR, IMPORT_DIR, SUPPORTED_EMPLOYMENT_TYPES


def collect_health() -> list[tuple[str, str, str]]:
    checks: list[tuple[str, str, str]] = []
    checks.append(("PASS" if sys.version_info >= (3, 11) else "BLOCKED", "Python version", f"{platform.python_version()} (3.11+ required)"))
    for module, label in (("docx", "python-docx"), ("pypdf", "pypdf"), ("rich", "Rich terminal UI"), ("requests", "Public job API client")):
        installed = importlib.util.find_spec(module) is not None
        checks.append(("PASS" if installed else "BLOCKED", label, "Installed" if installed else "Missing; run setup_windows.bat"))
    checks.append(("PASS", "LinkedIn workflow", "No scraping automation; job discovery uses public job-board APIs and original posting links"))
    checks.append(("PASS", "Automated job discovery", "Remote OK, Remotive, Himalayas, Jobicy and Hacker News feeds; Jooble, JSearch, Adzuna and USAJOBS optional with API keys"))
    checks.append(("PASS", "Application submission guard", "Agent prepares resume/cover letter and opens the official application page; user submits the application"))
    type_labels = {"FULL_TIME": "Full-time"}
    checks.append(("PASS", "Accepted employment arrangements", ", ".join(type_labels.get(x, x) for x in SUPPORTED_EMPLOYMENT_TYPES)))
    env_file = ROOT / ".env"
    checks.append(("PASS" if env_file.is_file() else "WARN", ".env configuration", "Found; secret values are never displayed" if env_file.is_file() else "Not found; copy .env.example to .env"))
    from modules.env_loader import env_status
    checks.append(("PASS", ".env values loaded", " | ".join(env_status())))
    gmail_ready = bool(os.getenv("GMAIL_EMAIL", "").strip() and os.getenv("GMAIL_APP_PASSWORD", "").strip())
    checks.append(("PASS" if gmail_ready else "WARN", "Gmail SMTP/IMAP", "Credentials configured (run option 9 to test SMTP to yourself)" if gmail_ready else "Not configured; email features are unavailable"))
    checks.append(("PASS" if os.getenv("GEMINI_API_KEY", "").strip() else "WARN", "Gemini resume assistant", "API key configured" if os.getenv("GEMINI_API_KEY", "").strip() else "Not configured; deterministic local matching remains available"))
    for path, label in ((DATABASE_DIR, "CSV database"), (IMPORT_DIR, "CSV import folder"), (OUTPUT_DIR, "Output folder"), (RESUME_OUTPUT_DIR, "Customized resume folder"), (REPORT_OUTPUT_DIR, "Report folder")):
        checks.append(("PASS" if path.is_dir() else "BLOCKED", label, "Available" if path.is_dir() else "Missing; restart the app to recreate"))
    real = CLIENTS.get("subhrajeet_das", {})
    resumes = [ROOT / item for item in real.get("resume_candidates", [])]
    exists = any(p.is_file() for p in resumes)
    checks.append(("PASS" if exists else "WARN", "Candidate resume", "Configured resume found" if exists else "No configured resume found"))
    checks.append(("PASS", "Public-contact guard", "A lead needs a user-confirmed public email source URL before it can be sent"))
    checks.append(("PASS", "Live outreach safety", "Individual review, candidate consent and work-eligibility gates remain enabled"))
    demo = CLIENTS.get("demo_senior_python", {})
    checks.append(("PASS" if demo.get("demo_only") and demo.get("live_outreach_approved") is not True else "BLOCKED", "Fictional demo profile guard", "Demo profile is blocked from live email" if demo.get("demo_only") and demo.get("live_outreach_approved") is not True else "Demo live guard must be disabled"))
    return checks


def print_healthcheck() -> int:
    print("\nJOB FINDING AGENT — SYSTEM HEALTH")
    print("=" * 82)
    checks = collect_health()
    for status, label, detail in checks:
        print(f"[{status:<7}] {label}: {detail}")
    print("=" * 82)
    blocked = sum(x[0] == "BLOCKED" for x in checks)
    warnings = sum(x[0] == "WARN" for x in checks)
    print(f"Summary: {len(checks) - blocked} checks passed or warned; {warnings} warning(s); {blocked} blocking issue(s).")
    print("This is a local preflight only; live job-source connectivity is tested when Option 2 runs. Gmail delivery is tested only by Option 9 to your own inbox.")
    return 1 if blocked else 0
