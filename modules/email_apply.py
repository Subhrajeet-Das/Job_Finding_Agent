"""Apply to a job by email: pick the CV for the role, tailor it, write the mail, attach, send.

Safety rules kept from the rest of the project:
* the recipient must be a contact email the job post itself published (never guessed);
* nothing is sent without the user typing an explicit confirmation;
* duplicate sends, the daily limit and demo profiles are blocked;
* only skills verified in the candidate profile AND the CV are ever mentioned.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.request
from datetime import datetime
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path

from config import ROOT, DAILY_SEND_LIMIT, EMAIL_DELAY_SECONDS
from modules.gmail_sender import _attach, is_valid_email, smtp_send_message, sent_today
from modules.job_agent import update_job
from modules.resume_customizer import tailor_resume
from modules.storage import candidate_already_contacted, load_history, record_sent

# Keyword -> role-group key (matches role_groups in client_config.py).
_GROUP_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("2", ("data analyst", "power bi", "bi analyst", "business intelligence", "reporting analyst", "analytics")),
    ("3", ("java", "spring", "full stack", "fullstack", "react", "typescript", "frontend", "front end")),
    ("1", ("python", "fastapi", "backend", "back end", "automation", "developer", "engineer")),
)


def role_group_for_title(title: str) -> str:
    """Return the role-group key ("1", "2" or "3") that best fits a job title."""
    t = (title or "").lower()
    for group, words in _GROUP_RULES:
        if any(w in t for w in words):
            return group
    return "1"


def _resolve(path_str: str) -> Path:
    p = Path(path_str).expanduser()
    return p if p.is_absolute() else ROOT / p


def pick_source_resume(candidate: dict, job: dict) -> Path:
    """CV for the role: role_resumes[group] if configured, else the default CV (DOCX preferred
    so it can be tailored, PDF as fallback)."""
    group = role_group_for_title(job.get("title", ""))
    configured = (candidate.get("role_resumes") or {}).get(group)
    options = ([configured] if configured else []) + list(candidate.get("resume_candidates", []))
    existing = [_resolve(p) for p in options if _resolve(p).is_file()]
    if not existing:
        raise FileNotFoundError("No CV found. Check resume_candidates / role_resumes in client_config.py.")
    docx = [p for p in existing if p.suffix.lower() == ".docx"]
    return docx[0] if docx else existing[0]


def prepare_attachment(candidate: dict, job: dict) -> dict:
    """Tailor the CV to the job. Falls back to the original CV (PDF preferred) if tailoring fails."""
    source = pick_source_resume(candidate, job)
    jd = (job.get("description") or "").strip()
    note = ""
    matched: list[str] = []
    attach: Path | None = None
    if len(jd) >= 40:
        try:
            labelled = f"Job Title: {job.get('title', '')}\n{jd}" if job.get("title") else jd
            result = tailor_resume(source, labelled, candidate)
            matched = list(result.get("matched_skills", []))
            attach = Path(result["pdf"]) if result.get("pdf") else Path(result["docx"])
            note = f"CV tailored for '{result.get('target_role')}'."
        except Exception as exc:  # tailoring is a nicety; the original CV is still a valid attachment
            note = f"Tailoring skipped ({type(exc).__name__}: {exc}); attaching your original CV."
    else:
        note = "Job post has too little description to tailor; attaching your original CV."
    if attach is None:
        pdfs = [_resolve(p) for p in candidate.get("resume_candidates", []) if p.lower().endswith(".pdf") and _resolve(p).is_file()]
        attach = pdfs[0] if pdfs else source
    if not matched:
        matched = skills_from_title(candidate, job.get("title", ""))
    # Gemini only when there is a real job description to ground it; otherwise it would invent duties.
    ai_text = ai_body(candidate, job, matched) if len(jd) >= 40 else None
    note += " Email written by Gemini from your verified facts." if ai_text else " Email written from the built-in template."
    return {"path": attach, "source": source, "matched_skills": matched, "note": note, "ai_text": ai_text,
            "group": role_group_for_title(job.get("title", ""))}


_PLACEHOLDER_NAMES = {"", "not identified", "not listed", "unknown", "n/a", "na", "none", "-", "—", "hiring team"}


def _real_name(value: str) -> str:
    v = (value or "").strip()
    return "" if v.lower() in _PLACEHOLDER_NAMES else v


_BAD_AI = re.compile(r"\[|\]|authori[sz]ed|work permit|visa|citizen|sponsorship|years of experience|verified|claim|employment duration|professional experience|day one|strong interest|I am writing", re.I)


def ai_body(candidate: dict, job: dict, matched_skills: list[str]) -> str | None:
    """Ask Gemini for ONE short paragraph, using only verified facts. Returns None on any problem
    so the caller falls back to the fixed template."""
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    facts = {
        "role": job.get("title", ""), "company": job.get("company", ""),
        "job_description_excerpt": (job.get("description") or "")[:2500],
        "candidate_level": "early-career, project-based experience only (no professional employment claimed)",
        "verified_skills_matching_job": matched_skills[:8] or candidate.get("verified_skills", [])[:6],
        "candidate_summary": candidate.get("experience", ""),
    }
    prompt = (
        "Write ONE paragraph (70-110 words) for a job-application email body. Use ONLY the facts below. "
        "Do not invent employers, years, projects, degrees or numbers. Do not mention visas, work "
        "authorization or citizenship. No greeting, no sign-off, no placeholders, no brackets. "
        "Do NOT start with 'I am writing' and do not repeat that this is an application (the email already says so). "
        "Never use the words 'verified', 'claim', 'duration' or 'day one'. Do not mention how much experience the "
        "candidate has or lacks. Start directly with the candidate's relevant project work and skills, then say how "
        "they fit the role's tasks. Plain text only.\n"
        + json.dumps(facts)
    )
    payload = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.4}}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            text = json.loads(resp.read().decode())["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception:
        return None
    text = re.sub(r"\s*\n\s*", " ", text).strip()
    if not 120 <= len(text) <= 1100 or _BAD_AI.search(text):
        return None
    return text


def last_sent(email: str, name: str) -> str:
    rows = [r for r in load_history() if r.get("recruiter_email", "").lower() == email.lower()
            and r.get("candidate", "").lower() == name.lower() and r.get("email_sent_status") == "sent" and r.get("is_test") != "1"]
    return f"{rows[-1].get('timestamp', '?')} — {rows[-1].get('subject', '')}" if rows else ""


def manual_job(candidate: dict, *, to_email: str, title: str, company: str = "",
               recruiter_name: str = "", description: str = "") -> dict:
    """A job the user found themselves (LinkedIn, Naukri, a friend…). The user supplies the contact
    email from the posting, which is what makes it an allowed recipient."""
    jid = "manual_" + hashlib.sha1(f"{to_email}|{title}|{company}".encode()).hexdigest()[:10]
    return {"job_id": jid, "title": title, "company": company, "source": "a job posting", "source_url": "manual entry",
            "market": "", "description": description, "recruiter_name": recruiter_name,
            "public_contact_email": to_email.strip(), "contact_evidence": "Email entered by the candidate from the job posting",
            "status": "NEW", "candidate": candidate.get("name", "")}


def skills_from_title(candidate: dict, title: str) -> list[str]:
    """Verified skills that literally appear in the job title (used when there is no description)."""
    low = (title or "").lower()
    found = []
    for skill in candidate.get("verified_skills", []):
        base = re.sub(r"\s*fundamentals$", "", skill.lower()).strip()
        if base and re.search(r"(?<![a-z0-9])" + re.escape(base) + r"(?![a-z0-9])", low):
            found.append(skill)
    return found


def build_subject(candidate: dict, job: dict) -> str:
    return f"Application for {job.get('title') or 'the open role'} – {candidate.get('name', 'Candidate')}"


def build_body(candidate: dict, job: dict, matched_skills: list[str], ai_text: str | None = None) -> str:
    name = candidate.get("name", "Candidate")
    title = job.get("title") or "the open position"
    company = job.get("company") or ""
    at_company = f" at {company}" if company else ""
    skills = matched_skills[:6] or candidate.get("verified_skills", [])[:5]
    contact = _real_name(job.get("recruiter_name", ""))
    greeting = f"Dear {contact}," if contact else "Dear Hiring Team,"
    links = []
    if candidate.get("linkedin"):
        links.append(f"LinkedIn: {candidate['linkedin']}")
    if candidate.get("github"):
        links.append(f"GitHub: {candidate['github']}")
    link_block = ("\n".join(links) + "\n") if links else ""
    sender_email = os.getenv("GMAIL_EMAIL", "").strip() or candidate.get("email", "")
    if ai_text:
        return (
            f"{greeting}\n\nI am writing to apply for the {title} position{at_company}. My CV is attached for your review.\n\n"
            f"{ai_text}\n\nThank you for your time and consideration.\n\n"
            f"Regards,\n{name}\n{candidate.get('phone', '')}\n{sender_email}\n"
            f"{candidate.get('location', '')}\n{link_block}"
        )
    return (
        f"{greeting}\n\n"
        f"I am writing to apply for the {title} position{at_company}, which I found on {job.get('source') or 'your job posting'}. "
        f"My CV is attached for your review.\n\n"
        "I am an early-career developer with project-based experience building Python applications, "
        "data-analysis workflows, backend APIs and applied-AI tools. "
        f"The skills in my CV that match this role include {', '.join(skills)}.\n\n"
        "I would be glad to share project details or complete any assessment you require. "
        "Thank you for your time and consideration.\n\n"
        f"Regards,\n{name}\n{candidate.get('phone', '')}\n{os.getenv('GMAIL_EMAIL', '').strip() or candidate.get('email', '')}\n"
        f"{candidate.get('location', '')}\n{link_block}"
    )


def build_message(candidate: dict, job: dict, attachment: Path, matched_skills: list[str], sender: str, ai_text: str | None = None) -> EmailMessage:
    to_addr = (job.get("public_contact_email") or "").strip()
    msg = EmailMessage()
    msg["From"] = sender or candidate.get("email", "")
    msg["To"] = to_addr
    msg["Subject"] = build_subject(candidate, job)
    msg["Message-ID"] = make_msgid(domain="gmail.com")
    msg.set_content(build_body(candidate, job, matched_skills, ai_text))
    _attach(msg, attachment)
    return msg


def _is_self(address: str, candidate: dict) -> bool:
    mine = {os.getenv("GMAIL_EMAIL", "").strip().lower(), (candidate.get("email") or "").strip().lower()} - {""}
    return (address or "").strip().lower() in mine


def check_ready(candidate: dict, job: dict) -> str | None:
    """Return a reason the job cannot be emailed, or None if it can."""
    if candidate.get("demo_only"):
        return "Demo profiles can never send real email."
    if job.get("status", "").upper() == "SKIPPED":
        return "This job is marked SKIPPED."
    email = (job.get("public_contact_email") or "").strip()
    if not is_valid_email(email):
        return "This job post has no published contact email. Use the application page instead (option 5)."
    if not job.get("contact_evidence"):
        return "No evidence that the email was published as a contact route in the post."
    if candidate_already_contacted(email, candidate.get("name", "")):
        return "You already emailed this address (sent " + (last_sent(email, candidate.get("name", "")) or "earlier") + "). Check your Gmail Sent folder."
    return None


def send_application(candidate: dict, job: dict, prepared: dict, *, dry_run: bool = True) -> tuple[bool, str]:
    """Build the message; send only when dry_run is False (caller must have confirmed with the user)."""
    reason = check_ready(candidate, job)
    if reason:
        return False, reason
    username = os.getenv("GMAIL_EMAIL", "").strip()
    password = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    attachment = Path(prepared["path"])
    try:
        msg = build_message(candidate, job, attachment, prepared["matched_skills"], username, prepared.get("ai_text"))
    except Exception as exc:
        return False, f"Could not prepare the email: {exc}"
    preview = (f"TO: {msg['To']}\nSUBJECT: {msg['Subject']}\nATTACHMENT: {attachment.name}\n\n"
               f"{msg.get_body(('plain',)).get_content()}")
    if dry_run:
        return True, "PREVIEW ONLY – nothing was sent.\n" + preview
    if not username or not password:
        return False, "Set GMAIL_EMAIL and GMAIL_APP_PASSWORD in .env first."
    if sent_today() >= DAILY_SEND_LIMIT:
        return False, f"Daily send limit reached ({DAILY_SEND_LIMIT}). Change DAILY_SEND_LIMIT in .env if needed."
    try:
        smtp_send_message(msg, username, password, [msg["To"]])
    except Exception as exc:
        return False, f"SMTP failed: {type(exc).__name__}: {exc}"
    try:
        record_sent({
            "lead_id": job.get("job_id", ""), "recruiter_name": job.get("recruiter_name", ""),
            "recruiter_email": msg["To"].lower(), "role": job.get("title", ""),
            "employment_types": job.get("employment_type", ""), "post_url": job.get("source_url", ""),
            "email_source_url": job.get("source_url", ""), "candidate": candidate.get("name", ""),
            "email_sent_status": "sent", "timestamp": datetime.now().isoformat(timespec="seconds"),
            "subject": str(msg["Subject"]), "message_id": str(msg["Message-ID"]),
            "followup_count": "0", "resume_path": str(attachment.resolve()), "replied": "0",
            "is_test": "1" if _is_self(msg["To"], candidate) else "",
        })
        if not _is_self(msg["To"], candidate):
            update_job(job["job_id"], status="APPLIED_EMAIL", public_contact_email=str(msg["To"]),
                       contact_evidence=job.get("contact_evidence", "")[:500])
    except Exception as exc:
        return True, f"Sent, but saving history failed. Do NOT resend. Error: {exc}"
    time.sleep(EMAIL_DELAY_SECONDS)
    return True, "Application email sent.\n" + preview
