"""Human-reviewed import of recruiter posts and explicitly published contacts."""
from __future__ import annotations
from datetime import datetime
import hashlib
import re
from urllib.parse import urlsplit
from modules.job_filter import (
    filter_post, eligibility_warnings, extract_job_location,
    extract_job_title, extract_employment_types, parse_age_hours,
)
from modules.storage import upsert_recruiters, upsert_manual_review_posts

EMAIL_RE = re.compile(r"^[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}$", re.I)
PLACEHOLDER_DOMAINS = {"example.com", "example.org", "example.net", "example.invalid"}


def _valid_https_url(value: str) -> bool:
    try:
        parsed = urlsplit((value or "").strip())
        return parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username and not parsed.password
    except ValueError:
        return False


def _is_real_public_email(value: str, *, allow_placeholder: bool = False) -> bool:
    email = (value or "").strip().lower()
    if not EMAIL_RE.fullmatch(email):
        return False
    domain = email.rsplit("@", 1)[-1]
    if domain in PLACEHOLDER_DOMAINS and not allow_placeholder:
        return False
    if email.startswith(("no-reply@", "noreply@", "donotreply@")):
        return False
    return True



def suggest_emails_in_post(text: str) -> list[str]:
    """Suggest address candidates found in user-pasted post text only.

    Suggestions are never accepted automatically; the CLI asks the user to
    select an address and confirm the public source URL.
    """
    values = set(re.findall(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", text or "", re.I))
    return sorted(value.lower() for value in values if _is_real_public_email(value))

def _normalise_bool(value) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


def import_manual_post(
    text: str,
    post_url: str,
    candidate: dict,
    target_role: str,
    *,
    recruiter_email: str = "",
    email_publicly_listed: bool = False,
    email_source_url: str = "",
    recruiter_name: str = "Not identified",
    company: str = "",
    role: str = "",
    location: str = "",
    employment_types: str = "",
    posted_age_hours: str | float | int = "",
    source_type: str = "linkedin_manual",
    demo_only: bool = False,
) -> tuple[str, str]:
    """Import a post typed/pasted by the user; never discovers emails itself."""
    content = (text or "").strip()
    if not content:
        return "rejected", "No post text was supplied."

    url = (post_url or "").strip()
    contact_url = (email_source_url or "").strip()
    email = (recruiter_email or "").strip().lower()
    actual_role = (role or extract_job_title(content) or target_role).strip()
    actual_location = (location or extract_job_location(content)).strip()
    age = parse_age_hours(content, posted_age_hours)
    allowed_public_email = bool(email_publicly_listed) and bool(contact_url) and _valid_https_url(contact_url)
    valid_contact = _is_real_public_email(email, allow_placeholder=demo_only) and allowed_public_email
    timestamp = datetime.now().isoformat(timespec="seconds")
    identity = "|".join([url, email, candidate.get("name", ""), actual_role])
    lead_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]

    post = {
        "lead_id": lead_id,
        "source_type": source_type,
        "company": company.strip(),
        "recruiter_name": recruiter_name.strip() or "Not identified",
        "recruiter_email": email if _is_real_public_email(email, allow_placeholder=demo_only) else "",
        "email_publicly_listed": "1" if valid_contact else "0",
        "email_source_url": contact_url if valid_contact else "",
        "role": actual_role,
        "employment_types": employment_types.strip() or ", ".join(extract_employment_types(content)),
        "post_url": url,
        "job_description": content,
        "location": actual_location,
        "posted_age_hours": age if age is not None else "",
        "candidate": candidate.get("name", ""),
        "eligibility_status": "pending",
        "eligibility_notes": "",
        "email_sent_status": "pending",
        "approved": "0",
        "timestamp": timestamp,
        "note": "",
        "demo_only": "1" if demo_only else "0",
    }

    # Match against the candidate's configured role families. The profile has
    # several search phrases (Python, Data Analyst, Power BI), not one title.
    try:
        from client_config import CANDIDATE_ROLES
        role_cfg = CANDIDATE_ROLES.get(candidate.get("role_config", ""), {})
        target_roles = role_cfg.get("search_roles") or [target_role]
    except Exception:
        target_roles = [target_role]
    checks = [filter_post(post, phrase, candidate) for phrase in target_roles]
    accepted = next((reason for ok, reason in checks if ok), None)
    if accepted is None:
        return "rejected", next((reason for ok, reason in checks if reason), "Job does not match configured roles")
    warnings = eligibility_warnings(post, candidate)
    post["eligibility_status"] = "needs_eligibility_review" if warnings else "eligible"
    post["eligibility_notes"] = " | ".join(warnings)

    missing = []
    if not url or not _valid_https_url(url):
        missing.append("valid original post URL")
    if not email:
        missing.append("public professional email address")
    elif not _is_real_public_email(email, allow_placeholder=demo_only):
        missing.append("valid non-placeholder professional email address")
    if email and not email_publicly_listed:
        missing.append("confirmation that the email is explicitly published for professional contact")
    if email and email_publicly_listed and not _valid_https_url(contact_url):
        missing.append("URL showing where the email was publicly listed")

    if missing:
        post["status"] = "needs_contact"
        post["note"] = "Missing: " + ", ".join(missing)
        upsert_manual_review_posts([post])
        return "manual_review", post["note"]

    added = upsert_recruiters([post])
    return "queued", "Lead passed job filters and was queued for human review." if added else "Lead was already in the database; existing record was updated."


def import_csv_row(row: dict, candidate: dict, target_role: str, *, demo_only: bool = False) -> tuple[str, str]:
    """Adapter for the user-maintained recruiter_posts.csv import template."""
    return import_manual_post(
        str(row.get("job_description") or row.get("post_text") or ""),
        str(row.get("post_url") or ""),
        candidate,
        target_role,
        recruiter_email=str(row.get("recruiter_email") or ""),
        email_publicly_listed=_normalise_bool(row.get("email_publicly_listed")),
        email_source_url=str(row.get("email_source_url") or ""),
        recruiter_name=str(row.get("recruiter_name") or "Not identified"),
        company=str(row.get("company") or ""),
        role=str(row.get("role") or ""),
        location=str(row.get("location") or ""),
        employment_types=str(row.get("employment_types") or ""),
        posted_age_hours=str(row.get("posted_age_hours") or ""),
        source_type="csv_import",
        demo_only=demo_only or _normalise_bool(row.get("demo_only")),
    )
