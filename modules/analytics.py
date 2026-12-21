"""Terminal-native analytics dashboard; no web server or browser dashboard."""
from __future__ import annotations
from collections import Counter
from datetime import datetime
from pathlib import Path
from config import REPORT_OUTPUT_DIR, FOLLOWUP_AFTER_DAYS
from modules.storage import load_recruiters, load_manual_review_posts, load_history, pending_followups


def dashboard_metrics() -> dict:
    leads = load_recruiters()
    manual = load_manual_review_posts()
    history = load_history()
    sent_rows = [r for r in history if r.get("email_sent_status") == "sent" and r.get("is_test") != "1"]
    sent = len(sent_rows)
    replied = sum(r.get("replied") == "1" for r in sent_rows)
    return {
        "total_leads": len(leads) + len(manual),
        "email_ready": len(leads),
        "pending_review": sum(r.get("approved") != "1" for r in leads),
        "approved": sum(r.get("approved") == "1" for r in leads),
        "manual_review": len(manual),
        "sent": sent,
        "replied": replied,
        "pending_reply": max(0, sent - replied),
        "followups_due": len(pending_followups(FOLLOWUP_AFTER_DAYS)),
        "test_emails": sum(r.get("is_test") == "1" for r in history),
        "demo_leads": sum(r.get("demo_only") == "1" for r in leads + manual),
        "eligibility_warnings": sum(bool(r.get("eligibility_notes")) for r in leads + manual),
        "by_role": Counter((r.get("role") or "Unknown") for r in leads + manual),
        "manual_lead_ids": {r.get("lead_id") for r in manual},
        "latest": sorted(leads + manual, key=lambda r: r.get("timestamp", ""), reverse=True)[:10],
        "history": history,
    }


def print_dashboard() -> dict:
    metrics = dashboard_metrics()
    try:
        from rich.console import Console
        from rich.panel import Panel
        from rich.table import Table
        console = Console()
        console.print(Panel.fit("[bold cyan]US TECH RECRUITMENT AUTOMATION[/bold cyan]\nTerminal analytics • local CSV data • no web app", border_style="cyan"))
        cards = Table(title="Pipeline overview", expand=True)
        cards.add_column("Metric")
        cards.add_column("Count", justify="right")
        for label, key in [
            ("Total leads", "total_leads"), ("Email-ready contacts", "email_ready"),
            ("Pending review", "pending_review"), ("Approved", "approved"),
            ("Manual review", "manual_review"), ("Eligibility warnings", "eligibility_warnings"),
            ("Demo leads", "demo_leads"), ("Emails sent", "sent"),
            ("Replies received", "replied"), ("Awaiting reply", "pending_reply"),
            ("Follow-ups due", "followups_due"), ("Self-test emails", "test_emails"),
        ]:
            cards.add_row(label, str(metrics[key]))
        console.print(cards)

        roles = Table(title="Leads by role", expand=True)
        roles.add_column("Role")
        roles.add_column("Count", justify="right")
        for role, count in metrics["by_role"].most_common(8):
            roles.add_row(role, str(count))
        console.print(roles)

        latest = Table(title="Latest leads", expand=True)
        latest.add_column("Company / Recruiter", overflow="fold")
        latest.add_column("Role", overflow="fold")
        latest.add_column("Location", overflow="fold")
        latest.add_column("Email", overflow="fold")
        latest.add_column("Status")
        for row in metrics["latest"]:
            is_manual = row.get("lead_id") in metrics["manual_lead_ids"]
            latest.add_row(
                (row.get("company") or row.get("recruiter_name") or "Not identified"),
                row.get("role", ""), row.get("location", ""),
                row.get("recruiter_email", "") or "Missing",
                "Manual review" if is_manual else ("Approved" if row.get("approved") == "1" else "Pending"),
            )
        if not metrics["latest"]:
            latest.add_row("No records yet", "—", "—", "—", "—")
        console.print(latest)
        console.print(f"[dim]Generated {datetime.now().strftime('%d %b %Y %H:%M:%S')} | Follow-up threshold: {FOLLOWUP_AFTER_DAYS} days[/dim]")
    except ImportError:
        print("US TECH RECRUITMENT AUTOMATION — TERMINAL DASHBOARD")
        for key, value in metrics.items():
            if key not in {"by_role", "latest", "history", "manual_lead_ids"}:
                print(f"{key}: {value}")
        print("Leads by role:", dict(metrics["by_role"]))
    return metrics


def export_dashboard_snapshot() -> str:
    """Optional plain-text snapshot for the project report; not an HTML/web app."""
    metrics = dashboard_metrics()
    REPORT_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORT_OUTPUT_DIR / "analytics_snapshot.txt"
    lines = [
        "US TECH RECRUITMENT AUTOMATION — ANALYTICS SNAPSHOT",
        f"Generated: {datetime.now().isoformat(timespec='seconds')}",
        "",
    ]
    for label, key in [
        ("Total leads", "total_leads"), ("Email-ready contacts", "email_ready"),
        ("Pending review", "pending_review"), ("Approved", "approved"),
        ("Manual review", "manual_review"), ("Emails sent", "sent"),
        ("Replies", "replied"), ("Follow-ups due", "followups_due"),
    ]:
        lines.append(f"{label}: {metrics[key]}")
    lines.extend(["", "Leads by role:"])
    lines.extend(f"- {role}: {count}" for role, count in metrics["by_role"].most_common())
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(path)
