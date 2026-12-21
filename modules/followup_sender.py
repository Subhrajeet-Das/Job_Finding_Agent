"""Threaded follow-up builder and sender; no follow-up without original Message-ID."""
from __future__ import annotations
import os
import time
from datetime import datetime
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path
from config import FOLLOWUP_AFTER_DAYS, MAX_FOLLOWUPS, EMAIL_DELAY_SECONDS
from client_config import CLIENTS
from modules.gmail_sender import smtp_send_message, is_demo_candidate, is_valid_email, _attach
from modules.storage import pending_followups, load_history, save_history

def build_followup_message(row: dict, candidate: dict, attachment: str | None = None) -> EmailMessage:
    original_id = (row.get("message_id") or "").strip()
    last_id = (row.get("last_followup_message_id") or "").strip()
    reply_parent = last_id or original_id
    if not original_id:
        raise ValueError("Original Message-ID missing; refusing unthreaded follow-up.")
    if not is_valid_email(row.get("recruiter_email", "")):
        raise ValueError("Recruiter email invalid.")
    message = EmailMessage()
    sender = os.getenv("GMAIL_EMAIL", "").strip() or candidate.get("email", "")
    if sender:
        message["From"] = sender
    message["To"] = row["recruiter_email"]
    subject = row.get("subject") or row.get("role") or "job opportunity"
    message["Subject"] = subject if subject.lower().startswith("re:") else f"Re: {subject}"
    message["Message-ID"] = make_msgid(domain="gmail.com")
    message["In-Reply-To"] = reply_parent
    references = [x for x in (row.get("references", "").split()) if x]
    for message_id in (original_id, last_id):
        if message_id and message_id not in references:
            references.append(message_id)
    message["References"] = " ".join(references)
    message.set_content(
        "Hello,\n\nI am following up on my earlier message about this opportunity. "
        "Please let me know whether the position is still open and whether you need any additional details.\n\n"
        f"Regards,\n{candidate.get('name','Candidate')}\n"
    )
    if attachment:
        _attach(message, attachment)
    return message

def send_followups(candidate_lookup: dict[str, dict] | None = None, dry_run: bool = True, approved: bool = False) -> list[str]:
    rows = pending_followups(FOLLOWUP_AFTER_DAYS)
    if not rows:
        return [f"No follow-ups are due (threshold: {FOLLOWUP_AFTER_DAYS} days)."]
    lookup = candidate_lookup or CLIENTS
    output = []
    for row in rows:
        name = row.get("candidate", "")
        candidate = next((c for c in lookup.values() if c.get("name","").lower() == name.lower()), None)
        if not candidate:
            output.append(f"Skipped {row.get('recruiter_email')}: candidate profile not found.")
            continue
        if not dry_run:
            if not approved:
                output.append("Live follow-up blocked: explicit approval required.")
                continue
            if not row.get("email_source_url"):
                output.append(f"Live follow-up blocked for {name}: public contact evidence URL is missing.")
                continue
            if is_demo_candidate(candidate) or candidate.get("live_outreach_approved") is not True or candidate.get("us_work_authorization_verified") is not True:
                output.append(f"Live follow-up blocked for {name}: demo or unverified candidate.")
                continue
        saved_resume = Path(row.get("resume_path", "")) if row.get("resume_path") else None
        resume = saved_resume if saved_resume and saved_resume.is_file() else next(
            (Path(p) for p in candidate.get("resume_candidates", []) if Path(p).is_file()), None
        )
        if not dry_run and not resume:
            output.append(f"Live follow-up blocked for {name}: candidate resume attachment is missing.")
            continue
        try:
            msg = build_followup_message(row, candidate, str(resume) if resume else None)
        except Exception as exc:
            output.append(f"Skipped {name}: {exc}")
            continue
        preview = f"TO: {msg['To']}\nSUBJECT: {msg['Subject']}\nIN-REPLY-TO: {msg['In-Reply-To']}\n\n{msg.get_content()}"
        if dry_run:
            output.append("TEST PREVIEW ONLY – no email sent.\n" + preview)
            continue
        username = os.getenv("GMAIL_EMAIL", "").strip()
        password = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
        if not username or not password:
            output.append("Live follow-up blocked: Gmail credentials missing.")
            continue
        try:
            smtp_send_message(msg, username, password, [msg["To"]])
            history = load_history()
            found = next((h for h in history if h.get("message_id") == row.get("message_id")), None)
            if found:
                found["followup_count"] = str(int(found.get("followup_count") or 0) + 1)
                found["last_followup_at"] = datetime.now().isoformat(timespec="seconds")
                found["last_followup_message_id"] = str(msg["Message-ID"])
                refs = [x for x in (found.get("references", "").split()) if x]
                for message_id in (str(row.get("message_id", "")), str(msg["Message-ID"])):
                    if message_id and message_id not in refs:
                        refs.append(message_id)
                found["references"] = " ".join(refs)
                save_history(history)
                output.append(f"Threaded follow-up sent to {msg['To']}.")
            else:
                output.append(f"Gmail accepted message for {msg['To']}; history row missing. Do not resend.")
            time.sleep(EMAIL_DELAY_SECONDS)
        except Exception as exc:
            output.append(f"Follow-up failed: {type(exc).__name__}: {exc}")
    return output
