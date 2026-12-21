"""Local-only dashboard for the Job Finding Agent.

* Read: jobs, sent emails, funnel, next actions  (GET /api/status)
* Write: change a job's status or notes only     (POST /api/update)

Safety: bound to 127.0.0.1, Host header checked (blocks DNS-rebinding), and every write needs the
random per-run token that only this process hands out (blocks other websites from posting to
localhost). The dashboard can NOT send email; sending stays in the terminal with SEND.
"""
from __future__ import annotations

import csv
import json
import os
import secrets
import webbrowser
from collections import Counter
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
JOBS = ROOT / "database" / "jobs.csv"
HISTORY = ROOT / "database" / "email_sent_history.csv"
HOST, PORT = "127.0.0.1", 8765
TOKEN = secrets.token_urlsafe(18)

ALLOWED_STATUSES = {"NEW", "APPROVED_TO_APPLY", "SKIPPED", "APPLIED", "INTERVIEW", "OFFER", "REJECTED"}
APPLIED_LIKE = {"APPLIED", "APPLIED_EMAIL", "INTERVIEW", "OFFER"}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _load_env() -> None:
    try:
        from modules.env_loader import load_env
        load_env()
    except Exception:
        pass


def _read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        with path.open("r", newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))
    except (OSError, csv.Error, UnicodeError):
        return []


def _int(value) -> int:
    try:
        return int(float(value or 0))
    except (ValueError, TypeError):
        return 0


def _parse_ts(value):
    try:
        return datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return None


JOB_FIELDS = ["job_id", "title", "company", "market", "location", "source", "match_score", "status",
              "date_posted", "age_days", "first_seen", "application_url", "source_url", "eligibility_note",
              "employment_type", "match_reasons", "public_contact_email", "contact_evidence",
              "recruiter_name", "notes"]


def _family(source: str) -> str:
    """'Jooble · ceipal.com' (rows saved by older versions) -> 'Jooble'."""
    return str(source or "").split(" · ")[0].strip() or "Unknown"


def _contact_links(company: str, title: str) -> list[dict]:
    if not company or company.lower() in ("not listed", "unknown"):
        return []
    try:
        from modules.search_links import recruiter_links
        return [{"label": label, "url": url} for label, url in recruiter_links(company, title)]
    except Exception:
        return []


def _role_searches() -> list[dict]:
    """LinkedIn / Indeed search links for the candidate's role groups (US + remote; India only if enabled)."""
    try:
        from client_config import CLIENTS, CANDIDATE_ROLES
        from modules.search_links import job_board_links
        from config import india_jobs_enabled
        markets = ["IN", "US", "REMOTE"] if india_jobs_enabled() else ["US", "REMOTE"]
        candidate = next(c for c in CLIENTS.values() if not c.get("demo_only"))
        groups = CANDIDATE_ROLES.get(candidate.get("role_config", ""), {}).get("role_groups", {})
        out = []
        for group in groups.values():
            term = (group.get("search_terms") or group.get("search_roles") or [""])[0]
            if term:
                out.append({"group": group.get("label", term), "term": term,
                            "links": [{"label": l, "url": u} for l, u in job_board_links(term, markets)]})
        return out
    except Exception:
        return []


def snapshot() -> dict:
    _load_env()
    daily_limit = _env_int("DAILY_SEND_LIMIT", 10)
    followup_days = _env_int("FOLLOWUP_AFTER_DAYS", 7)
    max_followups = _env_int("MAX_FOLLOWUPS", 1)

    try:
        from modules.job_agent import is_hidden_by_settings
    except Exception:
        def is_hidden_by_settings(row): return False
    jobs = [r for r in _read_csv(JOBS) if (r.get("status") or "NEW").upper() != "FILTERED_OUT" and not is_hidden_by_settings(r)]
    for r in jobs:
        r["status"] = (r.get("status") or "NEW").upper()
    jobs.sort(key=lambda r: (_int(r.get("match_score")), r.get("date_posted", "")), reverse=True)

    history = [r for r in _read_csv(HISTORY) if r.get("email_sent_status") == "sent" and r.get("is_test") != "1"]
    history.sort(key=lambda r: r.get("timestamp", ""), reverse=True)
    now = datetime.now()
    today = now.date()
    sent_today = sum(1 for r in history if (_parse_ts(r.get("timestamp")) or datetime.min).date() == today)
    replied = sum(1 for r in history if r.get("replied") == "1")
    awaiting = len(history) - replied
    followups_due = 0
    for r in history:
        ts = _parse_ts(r.get("timestamp"))
        if (r.get("replied") != "1" and ts and now - ts >= timedelta(days=followup_days)
                and _int(r.get("followup_count")) < max_followups):
            followups_due += 1

    for r in jobs:
        r["source"] = _family(r.get("source", ""))
    status_counts = Counter(r["status"] for r in jobs)
    applied_total = sum(status_counts[s] for s in APPLIED_LIKE)
    with_email = [r for r in jobs if r.get("public_contact_email")]
    ready_to_send = [r for r in with_email if r["status"] == "APPROVED_TO_APPLY"]
    unreviewed_email = [r for r in with_email if r["status"] == "NEW"]
    hot_new = [r for r in jobs if r["status"] == "NEW" and _int(r.get("match_score")) >= 75]
    gmail_ok = bool(os.getenv("GMAIL_EMAIL", "").strip() and os.getenv("GMAIL_APP_PASSWORD", "").strip())

    buckets = [0] * 10
    for r in jobs:
        buckets[min(9, max(0, _int(r.get("match_score")) // 10))] += 1

    sent = []
    for r in history[:300]:
        sent.append({
            "timestamp": r.get("timestamp", ""), "to": r.get("recruiter_email", ""),
            "name": r.get("recruiter_name", ""), "role": r.get("role", ""), "subject": r.get("subject", ""),
            "cv": Path(r.get("resume_path", "")).name if r.get("resume_path") else "",
            "replied": r.get("replied") == "1", "followups": _int(r.get("followup_count")),
        })

    job_rows = []
    for r in jobs[:600]:
        row = {k: r.get(k, "") or "" for k in JOB_FIELDS}
        row["status"] = r["status"]
        row["source"] = _family(row["source"])
        row["description"] = (r.get("description") or "")[:1600]
        row["contact_links"] = _contact_links(row["company"], row["title"])
        job_rows.append(row)

    return {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "token": TOKEN,
        "kpi": {
            "total": len(jobs), "new": status_counts["NEW"], "approved": status_counts["APPROVED_TO_APPLY"],
            "applied": applied_total, "interview": status_counts["INTERVIEW"] + status_counts["OFFER"],
            "skipped": status_counts["SKIPPED"] + status_counts["REJECTED"],
            "sent_total": len(history), "sent_today": sent_today, "daily_limit": daily_limit,
            "awaiting": awaiting, "replied": replied, "followups_due": followups_due,
            "with_email": len(with_email),
            "average_score": round(sum(_int(r.get("match_score")) for r in jobs) / len(jobs)) if jobs else 0,
        },
        "funnel": [
            {"label": "Jobs found", "value": len(jobs)},
            {"label": "Approved or applied", "value": status_counts["APPROVED_TO_APPLY"] + applied_total},
            {"label": "Applied", "value": applied_total},
            {"label": "Got a reply", "value": replied},
            {"label": "Interview / offer", "value": status_counts["INTERVIEW"] + status_counts["OFFER"]},
        ],
        "score_buckets": buckets,
        "markets": dict(Counter((r.get("market") or "Unknown") for r in jobs)),
        "sources": dict(Counter((r.get("source") or "Unknown") for r in jobs)),
        "statuses": dict(status_counts),
        "gmail_configured": gmail_ok,
        "searches": _role_searches(),
        "jobs": job_rows,
        "sent": sent,
    }


def update_job_fields(job_id: str, status, notes) -> tuple[bool, str]:
    if status is not None and status not in ALLOWED_STATUSES:
        return False, "Unknown status."
    if notes is not None and (not isinstance(notes, str) or len(notes) > 2000):
        return False, "Notes must be text of 2000 characters or less."
    from modules import job_agent
    if not any(r.get("job_id") == job_id for r in job_agent._read_jobs()):
        return False, "Job not found."
    changes = {}
    if status is not None:
        changes["status"] = status
    if notes is not None:
        changes["notes"] = notes.replace("\r", " ").strip()
    if not changes:
        return False, "Nothing to change."
    job_agent.update_job(job_id, **changes)
    return True, "Saved."


class Handler(BaseHTTPRequestHandler):
    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        port = self.server.server_address[1]
        return host in {f"127.0.0.1:{port}", f"localhost:{port}"}

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, payload: dict) -> None:
        self._send(code, json.dumps(payload, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_GET(self):
        if not self._host_ok():
            self.send_error(403); return
        path = urlparse(self.path).path
        if path == "/api/status":
            self._json(200, snapshot())
        elif path in ("/", "/index.html"):
            html = (ROOT / "dashboard.html").read_text(encoding="utf-8")
            self._send(200, html.encode(), "text/html; charset=utf-8")
        else:
            self.send_error(404)

    def do_POST(self):
        if not self._host_ok() or urlparse(self.path).path != "/api/update":
            self.send_error(403); return
        origin = self.headers.get("Origin")
        port = self.server.server_address[1]
        if origin and origin not in {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}:
            self.send_error(403); return
        if not secrets.compare_digest(self.headers.get("X-Dashboard-Token", ""), TOKEN):
            self._json(403, {"ok": False, "message": "Bad or missing token. Reload the page."}); return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 10_000:
                raise ValueError
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            job_id = str(data["job_id"])
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            self._json(400, {"ok": False, "message": "Bad request."}); return
        ok, message = update_job_fields(job_id, data.get("status"), data.get("notes"))
        self._json(200 if ok else 400, {"ok": ok, "message": message})

    def log_message(self, fmt, *args):
        print("[dashboard] " + fmt % args)


def main() -> None:
    url = f"http://{HOST}:{PORT}"
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Local dashboard running at {url}")
    print("Only this computer can open it. Press Ctrl+C to stop.")
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDashboard stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
