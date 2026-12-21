"""Job Finding Agent: public-source job discovery (US + worldwide remote).

Fetches jobs from official public feeds/APIs, filters them locally, ranks against
verified candidate skills, and extracts only contact details explicitly stated
in a job description. It does not scrape LinkedIn or submit applications.
"""
from __future__ import annotations

import csv
import html
import json
import os
import re
import time
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "database"
JOBS_CSV = DB / "jobs.csv"
CACHE_DIR = DB / "source_cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

FIELDS = [
    "job_id", "candidate", "source", "source_url", "application_url", "title",
    "company", "location", "market", "eligibility_note", "employment_type", "date_posted", "first_seen",
    "age_days", "description", "recruiter_name", "public_contact_email",
    "contact_evidence", "match_score", "match_reasons", "status", "notes",
]

SOURCES = {
    "Remote OK": "https://remoteok.com/api",
    "Remotive": "https://remotive.com/api/remote-jobs",
    "USAJOBS": "https://data.usajobs.gov/api/search",
    "Adzuna": "https://api.adzuna.com/v1/api/jobs/{country}/search/1",
    "Himalayas": "https://himalayas.app/jobs/api/search",
    "Jobicy": "https://jobicy.com/api/v2/remote-jobs",
    "Jooble": "https://jooble.org/api",
    "JSearch": "https://jsearch.p.rapidapi.com/search",
}

EMAIL_RE = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")
STATE_NAMES = {
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut",
    "delaware", "florida", "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa",
    "kansas", "kentucky", "louisiana", "maine", "maryland", "massachusetts", "michigan",
    "minnesota", "mississippi", "missouri", "montana", "nebraska", "nevada", "new hampshire",
    "new jersey", "new mexico", "new york", "north carolina", "north dakota", "ohio", "oklahoma",
    "oregon", "pennsylvania", "rhode island", "south carolina", "south dakota", "tennessee",
    "texas", "utah", "vermont", "virginia", "washington", "west virginia", "wisconsin", "wyoming",
    "district of columbia", "washington dc", "washington, dc",
}
STATE_CODES = set("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split())
INDIA_CITIES = {
    "ahmedabad", "bengaluru", "bangalore", "bhubaneswar", "chandigarh", "chennai",
    "coimbatore", "delhi", "gurgaon", "gurugram", "hyderabad", "indore", "jaipur",
    "kochi", "kolkata", "lucknow", "mumbai", "mysore", "nagpur", "noida", "pune",
    "surat", "thiruvananthapuram", "vadodara", "visakhapatnam",
}
INDIA_STATES = {
    "andhra pradesh", "arunachal pradesh", "assam", "bihar", "chhattisgarh", "goa",
    "gujarat", "haryana", "himachal pradesh", "jharkhand", "karnataka", "kerala",
    "madhya pradesh", "maharashtra", "manipur", "meghalaya", "mizoram", "nagaland",
    "odisha", "punjab", "rajasthan", "sikkim", "tamil nadu", "telangana", "tripura",
    "uttar pradesh", "uttarakhand", "west bengal",
}
GLOBAL_REMOTE_TERMS = ("worldwide", "anywhere", "work from anywhere", "global remote", "remote - global", "remote worldwide")


def is_india_location(location: str) -> bool:
    raw = (location or "").strip().lower()
    if not raw:
        return False
    if re.search(r"\b(india|bharat)\b", raw):
        return True
    if any(re.search(r"\b" + re.escape(city) + r"\b", raw) for city in INDIA_CITIES):
        return True
    if any(re.search(r"\b" + re.escape(state) + r"\b", raw) for state in INDIA_STATES):
        return True
    return False


def is_global_remote(location: str) -> bool:
    raw = (location or "").strip().lower()
    return any(term in raw for term in GLOBAL_REMOTE_TERMS)


def market_matches_location(location: str, markets: tuple[str, ...] | list[str]) -> bool:
    """Match India/US only with positive location evidence; globally remote is accepted for either."""
    selected = {str(x).upper() for x in markets}
    return (("IN" in selected and is_india_location(location)) or
            ("US" in selected and is_us_location(location)) or
            (bool(selected) and is_global_remote(location)))


def describe_market(location: str) -> str:
    india = is_india_location(location)
    united_states = is_us_location(location)
    if india and united_states:
        return "India + United States"
    if india:
        return "India"
    if united_states:
        return "United States"
    if is_global_remote(location):
        return "Worldwide remote"
    return "Not verified"


def eligibility_note(job: dict, candidate: dict) -> str:
    location = (job.get("location") or "").lower()
    description = (job.get("description") or "").lower()
    notes = []
    if is_global_remote(location):
        notes.append("Worldwide remote label; confirm the employer accepts applicants based in India.")
    elif is_us_location(job.get("location", "")):
        us_presence = ("must be in the us", "must reside in the us", "based in the us", "located in the united states",
                       "currently located in the united states", "us residents only", "us only")
        if any(term in description or term in location for term in us_presence):
            notes.append("US location restriction may apply; candidate is based in India. Verify eligibility before applying.")
        if any(term in description for term in ("us citizen", "u.s. citizen", "citizenship required", "security clearance")):
            notes.append("US citizenship or clearance requirement may apply; not verified for this candidate.")
        if not candidate.get("us_work_authorization_verified"):
            notes.append("US work authorization is not verified.")
    elif is_india_location(job.get("location", "")):
        notes.append("India location match; verify the exact work location and employment terms.")
    return " ".join(notes) or "Verify location, work authorization and hiring-country eligibility on the employer's page."


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_date(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)):
            stamp = float(value)
            if stamp > 100_000_000_000:  # tolerate millisecond timestamps from some APIs
                stamp /= 1000.0
            return datetime.fromtimestamp(stamp, tz=timezone.utc)
        text = str(value).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def clean_text(value: Any) -> str:
    text = html.unescape(str(value or ""))
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def is_us_location(location: str) -> bool:
    """Require positive US evidence; a blank/global remote label is not US proof."""
    raw = (location or "").strip().lower()
    if not raw:
        return False
    if re.search(r"\b(united states|u\.s\.a\.?|u\.s\.?|usa|us only|based in the us)\b", raw):
        return True
    if any(state in raw for state in STATE_NAMES):
        return True
    # State abbreviations are accepted only as standalone comma/space-delimited
    # location tokens, avoiding false positives in ordinary words.
    tokens = re.findall(r"(?<![A-Za-z])[A-Z]{2}(?![A-Za-z])", location)
    if any(token in STATE_CODES for token in tokens):
        return True
    return False


_SECRET_PARAM_RE = re.compile(r"(?i)(app_key|app_id|api_key|key)=[^&\s]+")


def _safe_err(exc: Exception, *secrets: str) -> str:
    """Error text with API keys removed (requests puts the full URL, query string included, in its messages)."""
    text = f"{type(exc).__name__}: {exc}"
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return _SECRET_PARAM_RE.sub(lambda m: m.group(1) + "=***", text)


def _fetch_json(source: str, url: str, *, params: dict | None = None,
                headers: dict | None = None, cache_hours: float = 6.0,
                method: str = "GET", json_body: dict | None = None) -> tuple[Any, str]:
    import hashlib
    secret_headers = {"authorization-key", "x-rapidapi-key"}
    cache_key = json.dumps({"params": params or {}, "body": json_body or {},
                            "headers": {k: v for k, v in (headers or {}).items() if k.lower() not in secret_headers}}, sort_keys=True)
    suffix = hashlib.sha256(cache_key.encode("utf-8")).hexdigest()[:10]
    cache_path = CACHE_DIR / (re.sub(r"[^a-z0-9]+", "_", source.lower()).strip("_") + "_" + suffix + ".json")
    cached: dict | None = None
    if cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            age = _utcnow() - datetime.fromisoformat(cached["fetched_at"])
            if age < timedelta(hours=cache_hours):
                return cached["data"], f"{source}: cache ({int(age.total_seconds() // 60)} min old)"
        except Exception:
            cached = None
    response = requests.request(method, url, params=params, headers=headers, json=json_body, timeout=25)
    response.raise_for_status()
    data = response.json()
    cache_path.write_text(json.dumps({"fetched_at": _utcnow().isoformat(), "data": data}, ensure_ascii=False), encoding="utf-8")
    return data, f"{source}: updated live"


def _normalize_remoteok(raw: Any) -> list[dict]:
    items = raw if isinstance(raw, list) else raw.get("jobs", []) if isinstance(raw, dict) else []
    result = []
    for item in items:
        if not isinstance(item, dict) or not item.get("position"):
            continue
        url = item.get("url") or (f"https://remoteok.com/remote-jobs/{item.get('id')}" if item.get("id") else "")
        result.append({
            "source": "Remote OK", "source_url": url, "application_url": item.get("apply_url") or url,
            "title": item.get("position", ""), "company": item.get("company", ""),
            "location": item.get("location", ""), "employment_type": item.get("job_type", ""),
            "date_posted": item.get("date") or item.get("epoch"),
            "description": clean_text(item.get("description", "")) + " " + clean_text(" ".join(item.get("tags", []) if isinstance(item.get("tags"), list) else [])),
        })
    return result


def _normalize_remotive(raw: Any) -> list[dict]:
    items = raw.get("jobs", []) if isinstance(raw, dict) else []
    result = []
    for item in items:
        if not isinstance(item, dict):
            continue
        url = item.get("url", "")
        result.append({
            "source": "Remotive", "source_url": url, "application_url": url,
            "title": item.get("title", ""), "company": item.get("company_name", ""),
            "location": item.get("candidate_required_location", ""),
            "employment_type": item.get("job_type", ""),
            "date_posted": item.get("publication_date", ""),
            "description": clean_text(item.get("description", "")) + " " + clean_text(" ".join(item.get("tags", []) if isinstance(item.get("tags"), list) else [])),
        })
    return result


def _normalize_himalayas(raw: Any) -> list[dict]:
    items = raw.get("jobs", raw.get("data", [])) if isinstance(raw, dict) else []
    result = []
    for item in items:
        if not isinstance(item, dict):
            continue
        restrictions = item.get("locationRestrictions") or []
        codes = set()
        for restriction in restrictions:
            if isinstance(restriction, dict):
                code = restriction.get("alpha2") or restriction.get("name") or ""
            else:
                code = restriction
            if str(code).strip():
                codes.add(str(code).strip().upper())
        if not codes:
            location = "Worldwide remote"
        else:
            names = []
            if codes.intersection({"IN", "INDIA"}): names.append("India")
            if codes.intersection({"US", "USA", "UNITED STATES", "UNITED STATES OF AMERICA"}): names.append("United States")
            location = ", ".join(names) if names else ", ".join(sorted(codes))
        company_slug = str(item.get("companySlug") or "").strip()
        slug = str(item.get("slug") or item.get("guid") or "").strip()
        if slug.lower().startswith("https://himalayas.app/"):
            page_url = slug  # the API's guid is already the full job URL
        elif company_slug and slug:
            page_url = f"https://himalayas.app/companies/{company_slug}/jobs/{slug.rsplit('/', 1)[-1]}"
        else:
            page_url = "https://himalayas.app"
        application = item.get("applicationLink") or page_url
        description = clean_text(item.get("description") or item.get("excerpt") or "")
        result.append({
            "source": "Himalayas", "source_url": page_url, "application_url": application,
            "title": item.get("title", ""), "company": item.get("companyName", ""),
            "location": location, "employment_type": item.get("employmentType", ""),
            "date_posted": item.get("pubDate", ""), "description": description,
        })
    return result


def _normalize_adzuna(raw: Any) -> list[dict]:
    items = raw.get("results", []) if isinstance(raw, dict) else []
    result = []
    for item in items:
        if not isinstance(item, dict):
            continue
        company = item.get("company") or {}
        location = item.get("location") or {}
        url = item.get("redirect_url", "")
        result.append({
            "source": "Adzuna", "source_url": url, "application_url": url,
            "title": item.get("title", ""), "company": company.get("display_name", "") if isinstance(company, dict) else str(company),
            "location": location.get("display_name", "") if isinstance(location, dict) else str(location),
            "employment_type": " ".join(str(item.get(k, "")) for k in ("contract_time", "contract_type")).strip(),
            "date_posted": item.get("created", ""),
            "description": clean_text(item.get("description", "")),
        })
    return result


def _first(item: dict, *keys: str, default: Any = "") -> Any:
    for key in keys:
        value = item.get(key)
        if value not in (None, "", []):
            return value
    return default


def _join(value: Any) -> str:
    return ", ".join(str(x) for x in value) if isinstance(value, list) else str(value or "")


def _normalize_jobicy(raw: Any) -> list[dict]:
    items = raw.get("jobs", []) if isinstance(raw, dict) else []
    result = []
    for item in items:
        if not isinstance(item, dict):
            continue
        url = _first(item, "url", "jobUrl", "link")
        result.append({
            "source": "Jobicy", "source_url": url, "application_url": url,
            "title": _first(item, "jobTitle", "job_title", "title"),
            "company": _first(item, "companyName", "company_name", "company"),
            "location": _join(_first(item, "jobGeo", "geo", "location")),
            "employment_type": _join(_first(item, "jobType", "job_type")),
            "date_posted": _first(item, "pubDate", "publishedAt", "date_posted", "date"),
            "description": clean_text(_first(item, "jobDescription", "description", "jobExcerpt")) + " " + clean_text(_join(_first(item, "jobLevel", "level"))),
        })
    return result


def _normalize_jooble(raw: Any) -> list[dict]:
    items = raw.get("jobs", []) if isinstance(raw, dict) else []
    result = []
    for item in items:
        if not isinstance(item, dict):
            continue
        url = item.get("link", "")
        board = str(item.get("source") or "").replace("www.", "").strip()
        snippet = clean_text(item.get("snippet", ""))
        if board and board.lower() != "jooble":
            snippet = f"Listed via {board}. {snippet}"
        result.append({
            "source": "Jooble", "source_url": url, "application_url": url,
            "title": clean_text(item.get("title", "")), "company": item.get("company", ""),
            "location": item.get("location", ""), "employment_type": item.get("type", ""),
            "date_posted": item.get("updated", ""), "description": snippet,
        })
    return result


def _normalize_jsearch(raw: Any) -> list[dict]:
    items = raw.get("data", []) if isinstance(raw, dict) else []
    result = []
    for item in items:
        if not isinstance(item, dict):
            continue
        code = str(item.get("job_country") or "").strip()
        country = {"IN": "India", "US": "United States"}.get(code.upper(), code)
        parts = [str(item.get(k) or "").strip() for k in ("job_city", "job_state")] + [country]
        location = ", ".join(p for p in parts if p) or str(item.get("job_location") or "")
        if item.get("job_is_remote"):
            location = ("Remote, " + location) if location else "Remote"
        publisher = str(item.get("job_publisher") or "").strip()
        url = item.get("job_apply_link") or ""
        listed = f"Listed via {publisher}. " if publisher else ""
        result.append({
            "source": "JSearch",
            "source_url": url, "application_url": url,
            "title": item.get("job_title", ""), "company": item.get("employer_name", ""),
            "location": location,
            "employment_type": item.get("job_employment_type") or _join(item.get("job_employment_types")),
            "date_posted": item.get("job_posted_at_datetime_utc") or item.get("job_posted_at_timestamp"),
            "description": listed + clean_text(item.get("job_description", "")),
        })
    return result


def source_family(source: str) -> str:
    """'Jooble · ceipal.com' (older saved rows) -> 'Jooble'. New rows already use one name."""
    return str(source or "").split(" · ")[0].strip() or "Unknown"


LEAD_SOURCES = {"Hacker News", "My lead"}
_ROLE_WORDS = re.compile(r"(?i)(developer|engineer|analyst|full[- ]?stack|back[- ]?end|front[- ]?end|data|software|python|java|react|programmer|intern)")
_GLOBAL_HINT = re.compile(r"(?i)(worldwide|anywhere|global|any time ?zone|international)")
_US_ONLY = re.compile(r"(?i)(\b(us|usa|u\.s\.)[- ]?(only|based|residents?|citizens?)|authori[sz]ed to work in the (us|united states)|must (be )?(located |based )?in the (us|united states)|us work authori[sz]ation)")
_LOCATION_PART = re.compile(r"(?i)(remote|onsite|on-site|hybrid|india|worldwide|anywhere|global|usa|u\.s|united states|\bus\b|, [A-Z]{2}\b)")
_GENERIC_SKILLS = {"git", "rest apis"}


def _hn_text(value: Any) -> str:
    text = re.sub(r"(?i)<\s*(p|br)\s*/?>", "\n", str(value or ""))
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"[ \t]+", " ", text).strip()


def _normalize_hn_hiring(raw: Any, candidate: dict | None = None) -> list[dict]:
    """Top-level comments of the monthly 'Ask HN: Who is hiring?' thread that (a) publish an apply-by-email
    address, (b) name a recognisable non-senior role, and (c) mention at least one of the candidate's skills."""
    children = raw.get("children", []) if isinstance(raw, dict) else []
    skills = [s.lower() for s in (candidate or {}).get("verified_skills", []) if s.lower() not in _GENERIC_SKILLS]
    out = []
    for comment in children:
        if not isinstance(comment, dict) or not comment.get("text") or not comment.get("id"):
            continue
        text = _hn_text(comment["text"])
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        parts = [p.strip() for p in (lines[0] if lines else "").split("|") if p.strip()]
        if len(parts) < 2:
            continue
        title = next((p for p in parts[1:] if _ROLE_WORDS.search(p) and len(p) <= 90), "")
        if not title or (_is_senior_title(title) and not re.search(r"(?i)junior|entry|graduate|intern", text[:600])):
            continue
        low = text.lower()
        if skills and not any(re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", low) for w in skills):
            continue
        url = f"https://news.ycombinator.com/item?id={comment['id']}"
        _name, email, evidence = _public_contact(text, url)
        if not email:
            continue
        location = next((p for p in parts[1:] if _LOCATION_PART.search(p) and p != title), "")
        head = text[:800]
        if _US_ONLY.search(head):
            location = (location + " US only").strip()
        elif _GLOBAL_HINT.search(head):
            location = (location + " Worldwide remote").strip()
        out.append({
            "source": "Hacker News", "source_url": url, "application_url": url, "title": title[:90],
            "company": parts[0][:80], "location": location, "employment_type": "",
            "date_posted": comment.get("created_at", ""), "description": text[:3000], "_skip_title": True,
        })
    return out


def add_manual_lead(candidate: dict, *, title: str, company: str, email: str, post_url: str = "",
                    text: str = "", location: str = "") -> dict:
    """Save a hiring post the user found (e.g. on LinkedIn) as a lead so it shows up with the other jobs."""
    now = _utcnow()
    url = post_url if post_url.startswith("https://") else "https://manual.local/lead"
    job = {"source": "My lead", "source_url": url, "title": title.strip(), "company": company.strip() or "Not listed"}
    row = {
        "job_id": _job_id({**job, "title": f"{title}|{email}"}), "candidate": candidate["name"], "source": "My lead",
        "source_url": url, "application_url": url if url.startswith("https://") and "manual.local" not in url else "",
        "title": title.strip(), "company": job["company"], "location": location or "Not stated",
        "market": describe_market(location) if location else "Not verified",
        "eligibility_note": "Entered by you from a public post; check location and eligibility in the post.",
        "employment_type": "Not stated", "date_posted": "Not provided by source",
        "first_seen": now.isoformat(timespec="seconds"), "age_days": "Unknown",
        "description": (text or "")[:12000], "recruiter_name": "Not identified",
        "public_contact_email": email.strip().lower(),
        "contact_evidence": f"Public post pasted by the candidate. Source: {post_url or 'not given'}"[:500],
        "match_score": str(_score({"title": title, "description": text}, candidate, {})[0]),
        "match_reasons": "Added by you from a public hiring post", "status": "NEW", "notes": "",
    }
    rows = _read_jobs()
    rows = [r for r in rows if r.get("job_id") != row["job_id"]]
    rows.append(row)
    _write_jobs(rows)
    return row


def _normalize_usajobs(raw: Any) -> list[dict]:
    items = (raw.get("SearchResult", {}) or {}).get("SearchResultItems", []) if isinstance(raw, dict) else []
    result = []
    for wrap in items:
        item = (wrap or {}).get("MatchedObjectDescriptor", {}) or {}
        locations = item.get("PositionLocation", []) or []
        location = "; ".join(x.get("LocationName", "") for x in locations if isinstance(x, dict))
        urls = item.get("PositionURI", "")
        result.append({
            "source": "USAJOBS", "source_url": urls, "application_url": urls,
            "title": item.get("PositionTitle", ""), "company": item.get("OrganizationName", "") or item.get("DepartmentName", ""),
            "location": location, "employment_type": "Full-time" if "full-time" in str(item).lower() else "",
            "date_posted": item.get("PublicationStartDate", ""),
            "description": clean_text(item.get("UserArea", {}).get("Details", {}).get("JobSummary", "")) + " " + clean_text(item.get("QualificationSummary", "")),
        })
    return result


def _is_senior_title(title: str) -> bool:
    t = (title or "").lower()
    return bool(re.search(r"(?<![a-z0-9])(?:sr\.?|senior|staff|principal|lead|manager|director|head|vp|vice president|chief|architect|executive)(?![a-z0-9])", t))


def _has_title_match(title: str, role_cfg: dict) -> bool:
    """Strictly match selected technical role families; reject unrelated analytics/sales titles."""
    original = (title or "").strip()
    t = re.sub(r"[^a-z0-9 ]", " ", original.lower())
    t = re.sub(r"\s+", " ", t).strip()
    if not t or _is_senior_title(t):
        return False
    irrelevant = ("sales", "account executive", "business development", "marketing", "recruiter",
                  "talent acquisition", "customer success", "customer support", "revenue operations")
    if any(term in t for term in irrelevant):
        return False

    roles = [re.sub(r"[^a-z0-9 ]", " ", str(r).lower()).strip() for r in role_cfg.get("search_roles", [])]
    if any(role and role in t for role in roles):
        return True

    # Role-family fallbacks are deliberately specific. The word "analytics" alone is not enough.
    python_role = "python" in t and any(x in t for x in ("developer", "engineer", "backend", "automation"))
    data_role = any(x in t for x in ("data analyst", "power bi", "bi analyst", "business intelligence analyst", "reporting analyst"))
    java_role = "java" in t and any(x in t for x in ("developer", "engineer", "backend"))
    spring_role = "spring boot" in t and any(x in t for x in ("developer", "engineer"))
    frontend_role = any(x in t for x in ("react developer", "typescript developer", "full stack developer"))
    allowed_titles = " ".join(roles)
    return ((python_role and "python" in allowed_titles) or
            (data_role and any(x in allowed_titles for x in ("data analyst", "power bi", "bi analyst", "reporting analyst"))) or
            (java_role and "java" in allowed_titles) or
            (spring_role and "spring boot" in allowed_titles) or
            (frontend_role and any(x in allowed_titles for x in ("react developer", "full stack developer", "typescript developer"))))


def _score(job: dict, candidate: dict, role_cfg: dict) -> tuple[int, list[str]]:
    title = (job.get("title") or "").lower()
    description = (job.get("description") or "").lower()
    skills = [s.lower() for s in candidate.get("verified_skills", [])]
    aliases = {
        "rest apis": ("rest api", "rest apis"),
        "power bi fundamentals": ("power bi",),
        "dax fundamentals": ("dax",),
    }
    matched = []
    for skill in skills:
        variants = aliases.get(skill, (skill,))
        if any(v in title or v in description for v in variants):
            matched.append(skill)
    reasons = ["Relevant selected role title"]
    if matched:
        reasons.append("Verified skills: " + ", ".join(matched[:8]))
    junior_signal = any(k in title for k in ("junior", "entry", "associate", "graduate", "early career", "intern"))
    if junior_signal:
        reasons.append("Junior/entry-level title signal")
    score = min(100, 35 + min(45, len(matched) * 9) + (20 if junior_signal else 0))
    return score, reasons

def _public_contact(description: str, source_url: str) -> tuple[str, str, str]:
    """Only return an email when the job text explicitly frames it as a contact route."""
    text = description or ""
    candidates = list(EMAIL_RE.finditer(text))
    for match in candidates:
        email = match.group(0)
        local = email.split("@", 1)[0].lower()
        if any(x in local for x in ("noreply", "no-reply", "example", "invalid", "privacy", "abuse", "support")):
            continue
        start, end = max(0, match.start() - 100), min(len(text), match.end() + 100)
        context = text[start:end].lower()
        cues = ("email", "contact", "send your resume", "send your cv", "apply by", "mailto", "reach out")
        if any(cue in context for cue in cues):
            name = "Not identified"
            name_match = re.search(r"(?:recruiter|contact|hiring manager)\s*[:\-]\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})", text[max(0, match.start()-160):match.start()])
            if name_match:
                name = name_match.group(1)
            evidence = text[start:end].strip()
            return name, email, evidence[:500] + f" | Source: {source_url}"
    return "Not listed", "", ""


def _normalize_employment(value: str) -> str:
    text = (value or "").lower().replace("_", " ").replace("-", " ")
    if "contract" in text or "freelance" in text:
        return "Contract"
    if "part time" in text:
        return "Part-time"
    if "full time" in text or "fulltime" in text:
        return "Full-time"
    if "intern" in text:
        return "Internship"
    return value.strip() if value else "Not stated"


def _job_id(job: dict) -> str:
    basis = f"{job.get('source')}|{job.get('source_url')}|{job.get('title')}|{job.get('company')}"
    import hashlib
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:20]


def _read_jobs() -> list[dict[str, str]]:
    if not JOBS_CSV.exists():
        JOBS_CSV.parent.mkdir(parents=True, exist_ok=True)
        return []
    with JOBS_CSV.open("r", newline="", encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def _write_jobs(rows: list[dict]) -> None:
    JOBS_CSV.parent.mkdir(parents=True, exist_ok=True)
    temp = JOBS_CSV.with_suffix(".tmp")
    with temp.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows([{field: row.get(field, "") for field in FIELDS} for row in rows])
    temp.replace(JOBS_CSV)


def discover_jobs(candidate: dict, role_cfg: dict, *, max_age_days: int = 30,
                  include_usajobs: bool = True, markets: tuple[str, ...] | list[str] = ("US",),
                  remote_only: bool = False) -> dict:
    """Search public sources and upsert relevant junior tech roles.

    markets: "US" = US-located jobs plus explicit worldwide-remote jobs. "IN" is only honoured when
    INCLUDE_INDIA_JOBS=1. remote_only keeps just remote jobs."""
    from config import india_jobs_enabled
    markets = tuple(dict.fromkeys(str(x).upper() for x in markets if str(x).upper() in {"IN", "US"}))
    if not india_jobs_enabled():
        markets = tuple(m for m in markets if m != "IN")
    if not markets:
        markets = ("IN", "US") if india_jobs_enabled() else ("US",)
    raw_jobs: list[dict] = []
    source_messages: list[str] = []
    errors: list[str] = []

    try:
        raw, msg = _fetch_json("Remote OK", SOURCES["Remote OK"], headers={"User-Agent": "Job-Finding-Agent/4.7"}, cache_hours=1.0)
        raw_jobs.extend(_normalize_remoteok(raw)); source_messages.append(msg)
    except Exception as exc:
        errors.append(f"Remote OK: {type(exc).__name__}: {exc}")

    try:
        # Remotive recommends no more than four requests/day; cache for six hours.
        raw, msg = _fetch_json("Remotive", SOURCES["Remotive"], params={"limit": 1000}, headers={"User-Agent": "Job-Finding-Agent/4.7"}, cache_hours=6.0)
        raw_jobs.extend(_normalize_remotive(raw)); source_messages.append(msg + " (24-hour publication delay; source attribution retained)")
    except Exception as exc:
        errors.append(f"Remotive: {type(exc).__name__}: {exc}")

    # Himalayas provides country-filtered public remote-job search, including India and the US.
    role_terms = list(dict.fromkeys(role_cfg.get("search_terms", [])))[:4]
    if not role_terms:
        role_terms = ["python developer", "data analyst"]
    for market in markets:
        for term in role_terms:
            try:
                params = {"q": term, "country": market,
                          "seniority": "Entry-level,Mid-level", "sort": "recent", "page": 1}
                raw, msg = _fetch_json("Himalayas", SOURCES["Himalayas"], params=params,
                                       headers={"User-Agent": "Job-Finding-Agent/4.7"}, cache_hours=6.0)
                raw_jobs.extend(_normalize_himalayas(raw))
                source_messages.append(f"{msg} (Himalayas: {market} / {term})")
            except Exception as exc:
                errors.append(f"Himalayas ({market}, {term}): {type(exc).__name__}: {exc}")

    adzuna_id = os.getenv("ADZUNA_APP_ID", "").strip()
    adzuna_key = os.getenv("ADZUNA_APP_KEY", "").strip()
    if adzuna_id and adzuna_key:
        roles = list(dict.fromkeys(role_terms))[:4]
        for market in markets:
            country = "in" if market == "IN" else "us"
            for role in roles:
                try:
                    params = {"app_id": adzuna_id, "app_key": adzuna_key, "results_per_page": 50,
                              "what": role, "content-type": "application/json"}
                    url = SOURCES["Adzuna"].format(country=country)
                    raw, msg = _fetch_json(f"Adzuna-{market}", url, params=params, cache_hours=6.0)
                    raw_jobs.extend(_normalize_adzuna(raw))
                    source_messages.append(f"{msg} (Adzuna {market}: {role})")
                except Exception as exc:
                    errors.append(f"Adzuna {market} ({role}): {_safe_err(exc, adzuna_id, adzuna_key)}")
    else:
        source_messages.append("Adzuna: skipped (optional app ID/key not configured)")

    api_key = os.getenv("USAJOBS_API_KEY", "").strip()
    user_email = os.getenv("USAJOBS_USER_EMAIL", "").strip()
    if "US" in markets and include_usajobs and api_key and user_email and not remote_only:
        try:
            keywords = "Python OR Data Analyst OR Power BI OR Business Intelligence"
            params = {"Keyword": keywords, "ResultsPerPage": 100, "WhoMayApply": "Public"}
            headers = {"Host": "data.usajobs.gov", "User-Agent": user_email, "Authorization-Key": api_key}
            raw, msg = _fetch_json("USAJOBS", SOURCES["USAJOBS"], params=params, headers=headers, cache_hours=6.0)
            raw_jobs.extend(_normalize_usajobs(raw)); source_messages.append(msg)
        except Exception as exc:
            errors.append(f"USAJOBS: {type(exc).__name__}: {exc}")
    elif "US" in markets and not remote_only:
        source_messages.append("USAJOBS: skipped (US-only source; optional API key not configured)")

    ua = {"User-Agent": "Job-Finding-Agent/4.7"}

    # Jobicy: public remote-job API, no key. Fair use asks for few requests a day, so cache for 6 hours.
    for term in role_terms[:3]:
        try:
            raw, msg = _fetch_json("Jobicy", SOURCES["Jobicy"], params={"count": 50, "tag": term[:50]}, headers=ua, cache_hours=6.0)
            raw_jobs.extend(_normalize_jobicy(raw)); source_messages.append(f"{msg} (Jobicy: {term})")
        except Exception as exc:
            errors.append(f"Jobicy ({term}): {_safe_err(exc)}")

    # Jooble: free API key (https://jooble.org/api/about). Aggregates many boards, including LinkedIn listings.
    jooble_key = os.getenv("JOOBLE_API_KEY", "").strip()
    if jooble_key:
        for market in markets:
            where = "India" if market == "IN" else "United States"
            for term in role_terms[:3]:
                try:
                    body = {"keywords": f"{term} remote" if remote_only else term, "page": "1"}
                    if not remote_only:
                        body["location"] = where
                    raw, msg = _fetch_json(f"Jooble-{market}{'-remote' if remote_only else ''}", f"{SOURCES['Jooble']}/{jooble_key}",
                                           method="POST", json_body=body, cache_hours=6.0)
                    raw_jobs.extend(_normalize_jooble(raw)); source_messages.append(f"{msg} (Jooble {market}: {term})")
                except Exception as exc:
                    errors.append(f"Jooble {market} ({term}): {_safe_err(exc, jooble_key)}")
    else:
        source_messages.append("Jooble: skipped (optional free API key JOOBLE_API_KEY not configured)")

    # JSearch (RapidAPI): Google-for-Jobs aggregator that includes LinkedIn, Indeed and Glassdoor listings.
    rapid_key = (os.getenv("JSEARCH_API_KEY", "") or os.getenv("RAPIDAPI_KEY", "")).strip()
    if rapid_key:
        for market in markets:
            where = "India" if market == "IN" else "United States"
            for term in role_terms[:2]:
                try:
                    params = {"query": f"{term} remote" if remote_only else f"{term} in {where}", "page": "1", "num_pages": "1",
                              "date_posted": "month"}
                    if not remote_only:
                        params["country"] = "in" if market == "IN" else "us"
                    raw, msg = _fetch_json(f"JSearch-{market}{'-remote' if remote_only else ''}", SOURCES["JSearch"], params=params,
                                           headers={"x-rapidapi-key": rapid_key, "x-rapidapi-host": "jsearch.p.rapidapi.com"}, cache_hours=12.0)
                    raw_jobs.extend(_normalize_jsearch(raw)); source_messages.append(f"{msg} (JSearch {market}: {term})")
                except Exception as exc:
                    errors.append(f"JSearch {market} ({term}): {_safe_err(exc, rapid_key)}")
    else:
        source_messages.append("JSearch (LinkedIn/Indeed/Glassdoor via RapidAPI): skipped (optional JSEARCH_API_KEY not configured)")

    # Hacker News "Ask HN: Who is hiring?": public monthly thread where companies often post an apply-by-email address.
    try:
        hits, _ = _fetch_json("HN thread", "https://hn.algolia.com/api/v1/search_by_date",
                              params={"tags": "story,author_whoishiring", "query": "Who is hiring", "hitsPerPage": 5}, cache_hours=12.0)
        thread = next((h for h in (hits.get("hits", []) if isinstance(hits, dict) else [])
                       if str(h.get("title", "")).lower().startswith("ask hn: who is hiring")), None)
        if thread and thread.get("objectID"):
            raw, msg = _fetch_json("HN hiring", f"https://hn.algolia.com/api/v1/items/{thread['objectID']}", cache_hours=12.0)
            hn_jobs = _normalize_hn_hiring(raw, candidate)
            raw_jobs.extend(hn_jobs)
            source_messages.append(f"{msg} (Hacker News Who is hiring: {len(hn_jobs)} post(s) with an apply-by-email address)")
    except Exception as exc:
        errors.append(f"Hacker News: {_safe_err(exc)}")

    now = _utcnow()
    filtered: list[dict] = []
    seen_ids: set[str] = set()
    for job in raw_jobs:
        title = (job.get("title") or "").strip()
        url = (job.get("source_url") or "").strip()
        if not title or not url or urlparse(url).scheme != "https":
            continue
        if not market_matches_location(job.get("location", ""), markets):
            continue
        if not india_jobs_enabled() and describe_market(job.get("location", "")) == "India":
            continue
        if remote_only and not _is_remote_job(job):
            continue
        if not job.get("_skip_title") and not _has_title_match(title, role_cfg):
            continue
        date = _parse_date(job.get("date_posted"))
        if date:
            age = max(0, (now - date).total_seconds() / 86400)
            if age > max_age_days:
                continue
        else:
            age = ""
        score, reasons = _score(job, candidate, role_cfg)
        if job.get("_skip_title"):
            reasons[0] = "Hiring post that publishes an apply-by-email address"
        if score <= 0:
            continue
        recruiter, email, evidence = _public_contact(job.get("description", ""), url)
        row = {
            "job_id": _job_id(job), "candidate": candidate["name"], "source": job.get("source", ""),
            "source_url": url, "application_url": job.get("application_url") or url,
            "title": title, "company": job.get("company") or "Not listed",
            "location": job.get("location") or "Not stated", "market": describe_market(job.get("location", "")),
            "eligibility_note": eligibility_note(job, candidate),
            "employment_type": _normalize_employment(job.get("employment_type", "")),
            "date_posted": date.isoformat(timespec="seconds") if date else "Not provided by source",
            "first_seen": now.isoformat(timespec="seconds"),
            "age_days": f"{age:.1f}" if isinstance(age, (int, float)) else "Unknown",
            "description": (job.get("description") or "")[:12000],
            "recruiter_name": recruiter, "public_contact_email": email,
            "contact_evidence": evidence, "match_score": str(score),
            "match_reasons": " | ".join(reasons), "status": "NEW", "notes": "",
        }
        if row["job_id"] not in seen_ids:
            filtered.append(row); seen_ids.add(row["job_id"])

    existing = _read_jobs()
    # Hide stale/legacy rows that violate the current selected role or market filters; keep their history in CSV.
    for old in existing:
        if old.get("candidate", "").lower() != candidate.get("name", "").lower():
            continue
        if source_family(old.get("source", "")) in LEAD_SOURCES:
            continue
        if not _has_title_match(old.get("title", ""), role_cfg) or not market_matches_location(old.get("location", ""), markets):
            old["status"] = "FILTERED_OUT"

    index = {row.get("job_id"): i for i, row in enumerate(existing)}
    added = updated = 0
    for row in filtered:
        key = row["job_id"]
        if key in index:
            old = existing[index[key]]
            row["status"] = old.get("status") if old.get("status") not in {"FILTERED_OUT", ""} else "NEW"
            row["notes"] = old.get("notes", "")
            existing[index[key]] = {**old, **row}
            updated += 1
        else:
            existing.append(row); index[key] = len(existing) - 1; added += 1
    existing.sort(key=lambda r: (int(r.get("match_score") or 0), r.get("date_posted", "")), reverse=True)
    _write_jobs(existing)
    by_market = {label: sum(1 for r in filtered if r.get("market") == label)
                 for label in ("India", "United States", "India + United States", "Worldwide remote")}
    by_market = {k: v for k, v in by_market.items() if v}
    return {"fetched": len(raw_jobs), "matched": len(filtered), "added": added,
            "updated": updated, "source_messages": source_messages, "errors": errors,
            "with_email": sum(1 for r in filtered if r.get("public_contact_email")), "remote_only": remote_only,
            "jobs": filtered, "database": str(JOBS_CSV), "markets": markets, "by_market": by_market}


def is_hidden_by_settings(row: dict) -> bool:
    """India-located jobs are hidden (not deleted) unless INCLUDE_INDIA_JOBS=1. Jobs you added yourself stay visible."""
    from config import india_jobs_enabled
    if india_jobs_enabled():
        return False
    return str(row.get("market", "")).strip() == "India" and source_family(row.get("source", "")) != "My lead"


_REMOTE_HINT = re.compile(r"(?i)\b(remote|work from (home|anywhere)|wfh|anywhere|worldwide)\b")
_REMOTE_SOURCES = {"Remote OK", "Remotive", "Himalayas", "Jobicy"}


def _is_remote_job(job: dict) -> bool:
    if source_family(job.get("source", "")) in _REMOTE_SOURCES:
        return True
    return bool(_REMOTE_HINT.search(f"{job.get('location', '')} {job.get('title', '')}"))


def list_candidate_jobs(candidate_name: str, *, status: str | None = None) -> list[dict[str, str]]:
    rows = [r for r in _read_jobs() if r.get("candidate", "").lower() == candidate_name.lower()
            and r.get("status", "NEW").upper() != "FILTERED_OUT" and not is_hidden_by_settings(r)]
    if status:
        rows = [r for r in rows if r.get("status", "").upper() == status.upper()]
    return sorted(rows, key=lambda r: int(r.get("match_score") or 0), reverse=True)


def update_job(job_id: str, **changes: str) -> None:
    rows = _read_jobs()
    for row in rows:
        if row.get("job_id") == job_id:
            for key, value in changes.items():
                if key in FIELDS:
                    row[key] = str(value)
            break
    _write_jobs(rows)


def generate_application_pack(job: dict, candidate: dict) -> Path:
    """Create a truthful cover letter text file; no unsupported facts are added."""
    out = ROOT / "output" / "applications"
    out.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^a-zA-Z0-9_-]+", "_", f"{candidate.get('name','candidate')}_{job.get('company','company')}_{job.get('title','role')}").strip("_")[:90]
    path = out / f"{safe}_cover_letter.txt"
    skills = ", ".join(candidate.get("verified_skills", [])[:8])
    body = (
        f"{candidate.get('name','Candidate')}\n{candidate.get('location','')}\n{candidate.get('email','')}\n"
        f"{candidate.get('phone','')}\n\n"
        f"Re: {job.get('title','') } — {job.get('company','')}\n\n"
        "Dear Hiring Team,\n\n"
        f"I am writing to express my interest in the {job.get('title','')} position at {job.get('company','')}. "
        "I am an early-career developer with project-based experience building Python applications, data-analysis workflows, "
        "and backend APIs. My relevant skills include " + skills + ".\n\n"
        "I would welcome the opportunity to discuss how my project experience and technical foundation could contribute to your team. "
        "I have kept this letter focused on skills and project experience and have not claimed professional employment duration "
        "or work authorization that has not been verified.\n\n"
        "Thank you for your consideration.\n\n"
        f"Sincerely,\n{candidate.get('name','Candidate')}\n\n"
        f"Job source: {job.get('source_url','')}\n"
    )
    path.write_text(body, encoding="utf-8")
    return path


def source_status() -> list[str]:
    return [
        "Remote OK JSON feed — https://remoteok.com/api (remote listings; retain the original posting link and credit).",
        "Remotive public API — https://remotive.com/api/remote-jobs (at most 4 requests/day; 24-hour delayed data; retain attribution).",
        "Himalayas Remote Jobs API — https://himalayas.app/api (public remote-job search; no key required; attribute and link to Himalayas).",
        "Jobicy remote-jobs API — https://jobicy.com/api/v2/remote-jobs (no key; a few requests a day; credit Jobicy).",
        "Jooble API — optional free key (JOOBLE_API_KEY); aggregates many boards, including LinkedIn listings, for India and the US.",
        "JSearch (RapidAPI) — optional key (JSEARCH_API_KEY); Google-for-Jobs data from LinkedIn, Indeed, Glassdoor and others.",
        "Adzuna job search — optional; requires developer app ID and app key; country-specific endpoint selected from the search menu.",
        "USAJOBS Search API — optional US-only source; requires a registered API key and user-agent email.",
        "No LinkedIn profile scraping, email guessing, private data collection, or application auto-submission.",
    ]
