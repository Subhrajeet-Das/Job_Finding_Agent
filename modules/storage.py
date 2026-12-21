"""Atomic CSV persistence for the terminal recruitment project."""
from __future__ import annotations
import csv
import os
import tempfile
from pathlib import Path
from threading import RLock
from typing import Iterable
from config import RECRUITERS_CSV, MANUAL_REVIEW_CSV, HISTORY_CSV

LOCK = RLock()

LEAD_FIELDS = [
    "lead_id", "source_type", "company", "recruiter_name", "recruiter_email",
    "email_publicly_listed", "email_source_url", "role", "employment_types",
    "post_url", "job_description", "location", "posted_age_hours", "candidate",
    "eligibility_status", "eligibility_notes", "email_sent_status", "approved",
    "timestamp", "note", "demo_only",
]
RECRUITER_FIELDS = LEAD_FIELDS
MANUAL_REVIEW_FIELDS = LEAD_FIELDS + ["status"]
HISTORY_FIELDS = [
    "lead_id", "recruiter_name", "recruiter_email", "role", "employment_types",
    "post_url", "email_source_url", "candidate", "email_sent_status", "timestamp",
    "subject", "message_id", "followup_count", "last_followup_at",
    "last_followup_message_id", "references", "resume_path", "replied", "is_test",
]


def _read_existing(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    try:
        with path.open("r", newline="", encoding="utf-8-sig") as stream:
            reader = csv.DictReader(stream)
            return list(reader.fieldnames or []), list(reader)
    except (OSError, UnicodeError, csv.Error) as exc:
        raise RuntimeError(f"Could not read CSV database safely: {path}: {exc}") from exc


def write_rows(path: Path, fields: list[str], rows: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.stem + "_", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({field: row.get(field, "") for field in fields})
        os.replace(tmp_name, path)
    finally:
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except OSError:
            pass


def ensure_csv(path: Path, fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.stat().st_size == 0:
        write_rows(path, fields, [])
        return
    current_fields, rows = _read_existing(path)
    if current_fields != fields:
        write_rows(path, fields, rows)


def read_rows(path: Path, fields: list[str]) -> list[dict[str, str]]:
    ensure_csv(path, fields)
    _, rows = _read_existing(path)
    return rows


def _lead_key(row: dict) -> tuple[str, str]:
    return (
        str(row.get("lead_id") or row.get("post_url") or "").strip().lower(),
        str(row.get("candidate", "")).strip().lower(),
    )


def load_recruiters() -> list[dict[str, str]]:
    return read_rows(RECRUITERS_CSV, RECRUITER_FIELDS)


def save_recruiters(rows: Iterable[dict]) -> None:
    with LOCK:
        write_rows(RECRUITERS_CSV, RECRUITER_FIELDS, rows)


def upsert_recruiters(new_rows: Iterable[dict]) -> int:
    """Persist only leads with a publicly listed, evidence-linked email and source post."""
    with LOCK:
        rows = load_recruiters()
        index = {_lead_key(row): i for i, row in enumerate(rows)}
        added = 0
        for source in new_rows:
            row = {**{f: "" for f in RECRUITER_FIELDS}, **source}
            row["recruiter_email"] = str(row.get("recruiter_email") or "").strip().lower()
            row["email_publicly_listed"] = str(row.get("email_publicly_listed") or "0")
            key = _lead_key(row)
            if not key[0] or not key[1] or not row["recruiter_email"]:
                continue
            if row["email_publicly_listed"] != "1" or not row.get("email_source_url") or not row.get("post_url"):
                continue
            if key in index:
                existing = rows[index[key]]
                for field, value in row.items():
                    if value not in ("", None):
                        existing[field] = value
            else:
                rows.append(row)
                index[key] = len(rows) - 1
                added += 1
        write_rows(RECRUITERS_CSV, RECRUITER_FIELDS, rows)
        return added


def load_manual_review_posts() -> list[dict[str, str]]:
    return read_rows(MANUAL_REVIEW_CSV, MANUAL_REVIEW_FIELDS)


def save_manual_review_posts(rows: Iterable[dict]) -> None:
    with LOCK:
        write_rows(MANUAL_REVIEW_CSV, MANUAL_REVIEW_FIELDS, rows)


def upsert_manual_review_posts(new_rows: Iterable[dict]) -> int:
    with LOCK:
        rows = load_manual_review_posts()
        index = {_lead_key(row): i for i, row in enumerate(rows)}
        added = 0
        for source in new_rows:
            row = {**{f: "" for f in MANUAL_REVIEW_FIELDS}, **source}
            key = _lead_key(row)
            if not key[0] or not key[1]:
                continue
            if key in index:
                old = rows[index[key]]
                for field, value in row.items():
                    if value not in ("", None):
                        old[field] = value
            else:
                rows.append(row)
                index[key] = len(rows) - 1
                added += 1
        write_rows(MANUAL_REVIEW_CSV, MANUAL_REVIEW_FIELDS, rows)
        return added


def load_history() -> list[dict[str, str]]:
    return read_rows(HISTORY_CSV, HISTORY_FIELDS)


def save_history(rows: Iterable[dict]) -> None:
    with LOCK:
        write_rows(HISTORY_CSV, HISTORY_FIELDS, rows)


def record_sent(row: dict) -> None:
    with LOCK:
        rows = load_history()
        rows.append({**{f: "" for f in HISTORY_FIELDS}, **row})
        write_rows(HISTORY_CSV, HISTORY_FIELDS, rows)


def candidate_already_contacted(recruiter_email: str, candidate_name: str) -> bool:
    email = recruiter_email.strip().lower()
    name = candidate_name.strip().lower()
    return any(
        r.get("recruiter_email", "").strip().lower() == email
        and r.get("candidate", "").strip().lower() == name
        and r.get("email_sent_status") == "sent"
        and r.get("is_test") != "1"
        for r in load_history()
    )


def pending_followups(after_days: int) -> list[dict]:
    from datetime import datetime, timedelta
    from config import MAX_FOLLOWUPS
    cutoff = datetime.now() - timedelta(days=after_days)
    result = []
    for row in load_history():
        if row.get("email_sent_status") != "sent" or row.get("replied", "0") == "1" or row.get("is_test") == "1":
            continue
        try:
            sent_at = datetime.fromisoformat(row.get("timestamp", ""))
        except (TypeError, ValueError):
            continue
        if sent_at <= cutoff and int(row.get("followup_count") or 0) < MAX_FOLLOWUPS and row.get("message_id"):
            result.append(row)
    return result


def mark_replied_by_message_ids(message_ids: set[str]) -> int:
    ids = {str(x).strip().strip("<>").lower() for x in message_ids if x}
    if not ids:
        return 0
    with LOCK:
        rows = load_history()
        changed = 0
        for row in rows:
            if row.get("email_sent_status") != "sent" or row.get("replied", "0") == "1":
                continue
            own = {
                str(row.get("message_id", "")).strip().strip("<>").lower(),
                str(row.get("last_followup_message_id", "")).strip().strip("<>").lower(),
            }
            own.discard("")
            if own & ids:
                row["replied"] = "1"
                changed += 1
        if changed:
            write_rows(HISTORY_CSV, HISTORY_FIELDS, rows)
        return changed


for path, fields in (
    (RECRUITERS_CSV, RECRUITER_FIELDS),
    (MANUAL_REVIEW_CSV, MANUAL_REVIEW_FIELDS),
    (HISTORY_CSV, HISTORY_FIELDS),
):
    ensure_csv(path, fields)
