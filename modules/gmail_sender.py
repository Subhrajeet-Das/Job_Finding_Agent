"""Gmail SMTP. Preview is default; live sending requires explicit approval and verified candidate gates."""
from __future__ import annotations
import os
import re
import smtplib
import ssl
import time
from datetime import datetime
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path

from config import DAILY_SEND_LIMIT, EMAIL_DELAY_SECONDS
from modules.email_generator import build_subject, build_email_body
from modules.storage import candidate_already_contacted, load_history, record_sent

EMAIL_RE = re.compile(r"^[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}$", re.I)

def is_valid_email(value: str) -> bool:
    return bool(EMAIL_RE.fullmatch((value or "").strip()))

def is_demo_candidate(candidate: dict) -> bool:
    return bool(candidate.get("demo_only") or "DEMO ONLY" in str(candidate.get("profile_mode", "")).upper())

def _attach(message: EmailMessage, path: str | Path) -> None:
    file = Path(path)
    if not file.is_file():
        raise FileNotFoundError(f"Resume not found: {file}")
    if file.suffix.lower() == ".pdf":
        message.add_attachment(file.read_bytes(), maintype="application", subtype="pdf", filename=file.name)
    elif file.suffix.lower() == ".docx":
        message.add_attachment(file.read_bytes(), maintype="application", subtype="vnd.openxmlformats-officedocument.wordprocessingml.document", filename=file.name)
    else:
        raise ValueError("Only PDF/DOCX attachments are accepted.")

def smtp_send_message(message: EmailMessage, username: str, password: str, recipients: list[str]) -> None:
    if not recipients:
        raise ValueError("No SMTP recipients specified.")
    with smtplib.SMTP("smtp.gmail.com", 587, timeout=30) as server:
        server.ehlo()
        server.starttls(context=ssl.create_default_context())
        server.ehlo()
        server.login(username, password)
        refused = server.send_message(message, to_addrs=recipients)
        if refused:
            raise smtplib.SMTPRecipientsRefused(refused)

def send_test_email_to_self() -> tuple[bool, str]:
    """Send a diagnostic message only to the configured Gmail account itself."""
    username = os.getenv("GMAIL_EMAIL", "").strip()
    password = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    if not username or not password:
        return False, "Configure GMAIL_EMAIL and GMAIL_APP_PASSWORD in .env first."
    if not is_valid_email(username):
        return False, "GMAIL_EMAIL is not a valid email address."
    message = EmailMessage()
    message["From"] = username
    message["To"] = username
    message["Subject"] = "Test email — US Tech Recruitment Terminal App"
    message["Message-ID"] = make_msgid(domain="gmail.com")
    message.set_content(
        "This is a test email sent by your US Tech Recruitment terminal project.\n\n"
        "The SMTP configuration is working. No recruiter or third party was contacted.\n"
    )
    try:
        smtp_send_message(message, username, password, [username])
    except Exception as exc:
        return False, f"SMTP test failed: {type(exc).__name__}: {exc}"
    record_sent({
        "recruiter_name": "Self-test",
        "recruiter_email": username,
        "role": "SMTP connectivity test",
        "candidate": "SYSTEM TEST",
        "email_sent_status": "sent",
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "subject": str(message["Subject"]),
        "message_id": str(message["Message-ID"]),
        "replied": "0",
        "is_test": "1",
    })
    return True, f"Test email sent to your own inbox: {username}. No recruiter was contacted."


def sent_today() -> int:
    today = datetime.now().date()
    count = 0
    for row in load_history():
        if row.get("email_sent_status") != "sent" or row.get("is_test") == "1":
            continue
        try:
            if datetime.fromisoformat(row.get("timestamp","")).date() == today:
                count += 1
        except ValueError:
            pass
    return count

def send_outreach(candidate: dict, recruiter: dict, attachment: str | None = None,
                  approved: bool = False, dry_run: bool = True) -> tuple[bool, str]:
    if not approved and not dry_run:
        return False, "Live send requires explicit human approval."
    if not recruiter.get("post_url"):
        return False, "Original source post URL is missing; record cannot be emailed."
    if str(recruiter.get("email_publicly_listed", "0")) != "1" or not recruiter.get("email_source_url"):
        return False, "Contact is not verified: require confirmation that this professional email was publicly listed and the URL where it was listed."
    if str(recruiter.get("demo_only", "0")) == "1":
        if not dry_run:
            return False, "DEMO DATA is permanently blocked from live email."
    if is_demo_candidate(candidate):
        if not dry_run:
            return False, "DEMO ONLY candidate is permanently blocked from live email."
    if not dry_run:
        if str(recruiter.get("approved", "0")) != "1":
            return False, "Lead must be explicitly approved in option 3 before sending."
        if candidate.get("live_outreach_approved") is not True:
            return False, "Live outreach is disabled until candidate consent is verified."
        if candidate.get("us_work_authorization_verified") is not True:
            return False, "Live outreach is blocked until US work authorization is verified."
        if not attachment:
            return False, "A tailored resume attachment is required for live outreach."
        if sent_today() >= DAILY_SEND_LIMIT:
            return False, f"Daily send limit reached ({DAILY_SEND_LIMIT})."

    email = (recruiter.get("recruiter_email") or "").strip()
    if not is_valid_email(email):
        return False, "Recruiter email is missing or invalid."
    if candidate_already_contacted(email, candidate.get("name", "")):
        return False, "Duplicate contact: this candidate already emailed this recruiter."
    if not candidate.get("name"):
        return False, "Candidate name missing."

    subject = build_subject(candidate, recruiter)
    body = build_email_body(candidate, recruiter)
    message = EmailMessage()
    username = os.getenv("GMAIL_EMAIL", "").strip()
    password = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    message["From"] = username or candidate.get("email", "preview@example.invalid")
    message["To"] = email
    message["Subject"] = subject
    message["Message-ID"] = make_msgid(domain="gmail.com")
    message.set_content(body)
    if attachment:
        try:
            _attach(message, attachment)
        except Exception as exc:
            return False, f"Attachment preparation failed: {exc}"

    preview = f"TO: {email}\nSUBJECT: {subject}\nMESSAGE-ID: {message['Message-ID']}\nATTACHMENT: {Path(attachment).name if attachment else '(none)'}\n\n{body}"
    if dry_run:
        return True, "TEST PREVIEW ONLY – no email was sent.\n" + preview
    if not username or not password:
        return False, "GMAIL_EMAIL / GMAIL_APP_PASSWORD are not configured."
    try:
        smtp_send_message(message, username, password, [email])
    except Exception as exc:
        return False, f"SMTP failed: {type(exc).__name__}: {exc}"

    record = {
        "recruiter_name": recruiter.get("recruiter_name", ""),
        "recruiter_email": email,
        "role": recruiter.get("role", ""),
        "employment_types": recruiter.get("employment_types", ""),
        "post_url": recruiter.get("post_url", ""),
        "email_source_url": recruiter.get("email_source_url", ""),
        "lead_id": recruiter.get("lead_id", ""),
        "candidate": candidate.get("name", ""),
        "email_sent_status": "sent",
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "subject": subject,
        "message_id": str(message["Message-ID"]),
        "followup_count": "0",
        "last_followup_at": "",
        "last_followup_message_id": "",
        "references": str(message.get("References", "")),
        "resume_path": str(Path(attachment).resolve()) if attachment else "",
        "replied": "0",
    }
    try:
        record_sent(record)
    except Exception as exc:
        return True, f"Gmail accepted the message, but history save failed. Do NOT resend. Message-ID: {message['Message-ID']}. Error: {exc}"
    time.sleep(EMAIL_DELAY_SECONDS)
    return True, f"Email sent to {email}.\n{preview}"
