"""Strict job eligibility checks; only post-body evidence may qualify a lead."""
from __future__ import annotations
import re
from config import SUPPORTED_EMPLOYMENT_TYPES, POST_MAX_AGE_HOURS

US_STATES = {
    "alabama","alaska","arizona","arkansas","california","colorado","connecticut","delaware",
    "florida","georgia","hawaii","idaho","illinois","indiana","iowa","kansas","kentucky",
    "louisiana","maine","maryland","massachusetts","michigan","minnesota","mississippi",
    "missouri","montana","nebraska","nevada","new hampshire","new jersey","new mexico",
    "new york","north carolina","north dakota","ohio","oklahoma","oregon","pennsylvania",
    "rhode island","south carolina","south dakota","tennessee","texas","utah","vermont",
    "virginia","washington","west virginia","wisconsin","wyoming","district of columbia",
}
US_ABBREVIATIONS = set("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".lower().split())
STATE_ALT = "|".join(sorted((re.escape(x) for x in US_ABBREVIATIONS), key=len, reverse=True))
TITLE_PATTERNS = [
    re.compile(r"^\s*(?:job\s*title|position|role|opening|title)\s*[:|]\s*(.+?)\s*$", re.I),
    re.compile(r"^\s*(?:we\s+(?:do\s+)?have|there\s+is)\s+(?:a\s+)?(?:job\s+)?opening\s+for\s+(.+?)\s*$", re.I),
    re.compile(r"^\s*(?:job\s+)?opening\s+for\s+(.+?)\s*$", re.I),
    re.compile(r"^\s*(?:we\s+are\s+hiring|hiring\s+for|looking\s+for)\s+(.+?)\s*$", re.I),
    re.compile(r"^\s*(?:immediate\s+)?hiring\s*[|:–—-]\s*(.+?)\s*$", re.I),
]
AGE_RE = re.compile(r"(?<![A-Za-z0-9])(\d+)\s*(m|min|mins|minutes?|h|hr|hrs|hours?|d|days?|w|weeks?)(?:\s*[·•]|\s+ago|\b)", re.I)
POST_AGE_LINE_RE = re.compile(
    r"^\s*(?:(?:.{1,100}?[·•]\s*)?)(?:just\s+now|now|\d+\s*(?:m|min|mins|minutes?|h|hr|hrs|hours?|d|days?|w|weeks?)(?:\s*(?:[·•]|ago|edited))*)\s*$",
    re.I,
)


def _clean_title(value: str) -> str:
    value = re.sub(r"\s+", " ", value or "").strip(" .,:-–—|")
    value = re.split(r"\s+(?:[-–—|]|\()\s*", value, maxsplit=1)[0].strip(" .,:-–—|()")
    value = re.sub(r"^(?:a|an|the)\s+", "", value, flags=re.I)
    return value


def extract_job_title(text: str) -> str:
    for raw in (text or "").splitlines():
        line = re.sub(r"^[^\w]+", "", raw.strip())
        for pattern in TITLE_PATTERNS:
            match = pattern.search(line)
            if match:
                candidate = _clean_title(match.group(1))
                if 2 <= len(candidate) <= 100:
                    return candidate
    for raw in (text or "").splitlines():
        line = re.sub(r"^[^\w]+", "", raw.strip())
        if re.search(r"\b(?:developer|engineer|analyst|architect|specialist)\b", line, re.I) and len(line) < 100:
            candidate = _clean_title(line)
            if candidate:
                return candidate
    return ""


def _looks_like_city_state(line: str) -> bool:
    return bool(re.search(
        rf"\b[A-Z][A-Za-z.'-]+(?:\s+[A-Z][A-Za-z.'-]+){{0,3}},?\s+(?:{STATE_ALT})\b",
        line or "",
        re.I,
    ))


def extract_job_location(text: str) -> str:
    lines = [re.sub(r"^[^\w]+", "", raw.strip()) for raw in (text or "").splitlines()]
    for line in lines:
        match = re.match(r"^(?:job\s+)?location\s*:\s*(.+)$", line, re.I)
        if match:
            return match.group(1).strip()
    for line in lines:
        if re.search(r"\b(?:remote\s*(?:[-–:]|in\s+)?\s*(?:the\s+)?(?:usa|u\.?s\.?|united\s+states)|united\s+states|u\.?s\.?a\.?)\b", line, re.I):
            return line.strip()
        if re.search(r"\b(?:candidates?|applicants?)\s+(?:must\s+be\s+)?based\s+in\s+(?:the\s+)?(?:usa|u\.?s\.?|united\s+states)\b", line, re.I):
            return "USA"
    for line in lines:
        if _looks_like_city_state(line):
            match = re.search(rf"([A-Z][A-Za-z.'-]+(?:\s+[A-Z][A-Za-z.'-]+){{0,3}},?\s+(?:{STATE_ALT}))\b", line, re.I)
            if match:
                return match.group(1).strip()
    for line in lines:
        lowered = line.lower()
        if len(line) <= 100 and any(re.search(rf"\b{re.escape(state)}\b", lowered) for state in US_STATES):
            return line.strip()
    return ""


def is_us_location(location: str) -> bool:
    original = (location or "").strip()
    value = original.lower()
    if not value:
        return False
    if re.search(r"\b(?:india|canada|uk|united kingdom|europe|australia|philippines)\b", value):
        return False
    if re.search(r"\b(?:united states|u\.s\.a\.?|usa)\b", value):
        return True
    if re.search(r"\bremote\s*(?:[-–:]|in\s+)?\s*(?:the\s+)?(?:u\.?s\.?|us)\b", value):
        return True
    if re.search(r"\b(?:u\.?s\.?|us)[ -]based\b|\bbased in (?:the )?(?:u\.?s\.?|us)\b", value):
        return True
    upper = original.upper()
    # A two-letter state abbreviation is accepted only in a city/state pattern,
    # not as an arbitrary occurrence of "US" in a group or company name.
    if _looks_like_city_state(upper):
        return True
    if any(re.search(rf"\b{re.escape(state)}\b", value) for state in US_STATES):
        return True
    return False


def parse_age_hours(text: str = "", posted_age_hours: float | int | str | None = None) -> float | None:
    if posted_age_hours not in (None, ""):
        try:
            return float(posted_age_hours)
        except (TypeError, ValueError):
            pass
    raw_text = text or ""
    # Prefer a standalone LinkedIn timestamp line so body text such as "within 2 hours"
    # cannot be mistaken for the post age.
    match = None
    for line in raw_text.splitlines():
        clean_line = line.strip()
        if re.fullmatch(r"(?:.{1,100}?[·•]\s*)?(?:just\s+)?now", clean_line, re.I):
            return 0.0
        if POST_AGE_LINE_RE.match(clean_line):
            match = AGE_RE.search(line)
            if match:
                break
    if match is None:
        match = AGE_RE.search(raw_text)
    if not match:
        return None
    number = float(match.group(1))
    unit = match.group(2).lower()
    if unit.startswith("m"):
        return number / 60
    if unit.startswith("h"):
        return number
    if unit.startswith("d"):
        return number * 24
    return number * 24 * 7


EMPLOYMENT_TYPE_PATTERNS = {
    "C2C": re.compile(r"(?:\bc\s*2\s*c\b|\bcorp(?:oration)?\s*[- ]?to\s*[- ]?corp(?:oration)?\b|\bcorp\s+2\s+corp\b)", re.I),
    "W2": re.compile(r"\bw\s*[- ]?\s*2\b", re.I),
    "FULL_TIME": re.compile(r"\bfull[\s-]?time\b", re.I),
    "CONTRACT": re.compile(r"\bcontract(?:or|ual)?\b", re.I),
}

_NEGATION_BEFORE = re.compile(
    r"\b(?:no|not|never|without|excluding|don't\s+accept|do\s+not\s+accept|"
    r"cannot\s+accept|can't\s+accept|not\s+accepting|not\s+available\s+for|"
    r"not\s+open\s+to)\s+(?:the\s+)?$", re.I
)
_NEGATION_AFTER = re.compile(
    r"^\s*(?:is\s+)?(?:not\s+(?:accepted|available|supported|offered|considered)|"
    r"is\s+excluded|isn't\s+accepted)\b", re.I
)


def _is_negated_type_mention(text: str, start: int, end: int) -> bool:
    prefix = text[max(0, start - 55):start]
    suffix = text[end:end + 55]
    return bool(_NEGATION_BEFORE.search(prefix) or _NEGATION_AFTER.search(suffix))


def extract_employment_types(text: str) -> list[str]:
    """Return explicitly offered employment arrangements, excluding negated mentions.

    The function can read either job-description text or structured fields. The
    output order is stable for storage, display, and filtering.
    """
    source = str(text or "")
    found: list[str] = []
    for label, pattern in EMPLOYMENT_TYPE_PATTERNS.items():
        if any(not _is_negated_type_mention(source, m.start(), m.end()) for m in pattern.finditer(source)):
            found.append(label)
    return found


def _employment_label(value: str) -> str:
    return {"FULL_TIME": "Full-time"}.get(value, value)


def has_explicit_c2c(text: str) -> bool:
    """Compatibility helper: true only when C2C is positively offered."""
    return "C2C" in extract_employment_types(text)


def requires_us_citizenship(text: str) -> bool:
    """Detect citizenship, US-person, permanent-resident and clearance gates."""
    return bool(re.search(
        r"(?:u\.?s\.?\s+citizens?\s+only|only\s+u\.?s\.?\s+citizens?|must\s+be\s+(?:a\s+)?u\.?s\.?\s+citizen|citizenship\s+required|u\.?s\.?\s+persons?\s+only|green\s+card\s+holders?\s+only|permanent\s+residents?\s+only|active\s+(?:secret|top secret|ts/sci)\s+clearance)",
        text or "", re.I
    ))


def requires_us_work_authorization(text: str) -> bool:
    """Detect explicit US work-authorisation and no-sponsorship constraints."""
    return bool(re.search(
        r"(?:must\s+be\s+(?:(?:legally\s+)?authorized|authorised|eligible)\s+to\s+work\s+in\s+(?:the\s+)?u\.?s\.?|"
        r"u\.?s\.?\s+work\s+authorization\s+(?:is\s+)?required|"
        r"valid\s+(?:u\.?s\.?\s+)?work\s+authorization\s+required|"
        r"must\s+already\s+have\s+(?:valid\s+)?(?:u\.?s\.?\s+)?work\s+authorization|"
        r"green\s+card\s*/?\s*ead\s+only|gc\s*/?\s*ead\s+only|"
        r"(?:no|cannot|will\s+not)\s+(?:provide\s+)?(?:visa\s+)?sponsorship|"
        r"sponsorship\s+(?:is\s+)?not\s+available|without\s+(?:the\s+need\s+for\s+)?sponsorship|"
        r"must\s+not\s+require\s+sponsorship|h1b\s+transfer\s+only)",
        text or "", re.I
    ))


def experience_years_required(text: str) -> int | None:
    patterns = [
        r"\b(?:minimum|min\.?|at\s+least|experience\s*[:=-])\s*(\d{1,2})\s*(?:\+|plus)?\s*years?\b",
        r"\b(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})\s*\+?\s*years?\b",
        r"\b(\d{1,2})\s*\+\s*years?\b",
    ]
    values = []
    for pattern in patterns:
        for match in re.finditer(pattern, text or "", re.I):
            values.append(int(match.group(1)))
    return max(values) if values else None


def _family_tokens(role: str) -> set[str]:
    tokens = set(re.findall(r"[a-z0-9]+", (role or "").lower()))
    return tokens - {"junior","jr","entry","level","associate","senior","sr","mid","intermediate"}


def role_matches(post_text: str, target_role: str) -> bool:
    title = extract_job_title(post_text).lower()
    if not title:
        return False
    title_tokens = set(re.findall(r"[a-z0-9]+", title))
    query_tokens = _family_tokens(target_role)
    if not query_tokens:
        return False
    if "python" in query_tokens or "fastapi" in query_tokens:
        return bool(title_tokens & {"python", "fastapi"}) and bool(title_tokens & {"developer", "engineer", "programmer", "analyst"})
    if "power" in query_tokens and "bi" in query_tokens:
        return ({"power", "bi"} <= title_tokens or {"business", "intelligence"} <= title_tokens or "bi" in title_tokens) and bool(title_tokens & {"analyst", "developer", "engineer", "specialist"})
    if {"business", "intelligence"} <= query_tokens or {"bi", "analyst"} <= query_tokens:
        return ({"business", "intelligence"} <= title_tokens or {"power", "bi"} <= title_tokens or "bi" in title_tokens) and bool(title_tokens & {"analyst", "developer", "engineer", "specialist"})
    if {"data", "analyst"} <= query_tokens:
        return {"data", "analyst"} <= title_tokens or {"business", "intelligence", "analyst"} <= title_tokens or {"bi", "analyst"} <= title_tokens
    if {"data", "engineer"} <= query_tokens:
        return "data" in title_tokens and bool(title_tokens & {"engineer", "developer", "architect"})
    if "reporting" in query_tokens and "analyst" in query_tokens:
        return "analyst" in title_tokens and bool(title_tokens & {"reporting", "data", "bi"})
    return query_tokens.issubset(title_tokens)


def _requires_us_based_candidate(text: str) -> bool:
    return bool(re.search(
        r"(?:available\s+(?:only\s+)?for\s+(?:candidates?\s+)?based\s+in\s+(?:the\s+)?(?:usa|u\.?s\.?|united\s+states)|"
        r"(?:candidates?|applicants?)\s+(?:must\s+be\s+)?based\s+in\s+(?:the\s+)?(?:usa|u\.?s\.?|united\s+states)|"
        r"only\s+(?:candidates?\s+)?currently\s+in\s+(?:the\s+)?(?:usa|u\.?s\.?|united\s+states)|"
        r"must\s+(?:be\s+)?located\s+in\s+(?:the\s+)?(?:usa|u\.?s\.?|united\s+states)|"
        r"must\s+reside\s+in\s+(?:the\s+)?(?:usa|u\.?s\.?|united\s+states)|"
        r"us[- ]based\s+candidates?\s+only|within\s+the\s+united\s+states\s+only)",
        text or "", re.I
    ))


def _is_onsite_or_hybrid(text: str) -> bool:
    return bool(re.search(r"\b(?:on[ -]?site|onsite|in[ -]?office|wfo|work\s+from\s+office|hybrid)\b", text or "", re.I))


def eligibility_warnings(post: dict, candidate_profile: dict | None = None) -> list[str]:
    """Return eligibility caveats without hiding otherwise relevant US jobs."""
    text = str(post.get("job_description") or post.get("text") or "")
    profile = candidate_profile or {}
    warnings: list[str] = []
    if requires_us_citizenship(text):
        warnings.append("Post mentions US citizenship / US-person / clearance requirements; verify eligibility separately")
    if requires_us_work_authorization(text):
        warnings.append("Post mentions US work authorization or no-sponsorship conditions; verify eligibility separately")
    if _requires_us_based_candidate(text):
        warnings.append("Post may require candidates already located in the United States")
    if _is_onsite_or_hybrid(text) and not is_us_location(str(profile.get("location") or "")):
        warnings.append("On-site / hybrid arrangement may require physical presence in the United States")
    years = experience_years_required(text)
    if years is not None and years >= 5 and not profile.get("demo_only"):
        warnings.append(f"Job description mentions {years}+ years of experience; compare this with the candidate profile")
    return warnings


def filter_post(post: dict, target_role: str, candidate_profile: dict | None = None, extra_exclusions=()) -> tuple[bool, str]:
    """Filter job fit by US location, role family, age and explicit employment type.

    Work-authorisation and location-of-candidate caveats are warnings, not hard
    discovery filters. This lets the terminal dashboard display US leads while
    the separate live-send gate remains closed until a candidate is verified.
    """
    text = str(post.get("job_description") or post.get("text") or "")
    title = str(post.get("role") or extract_job_title(text)).strip()
    if not title:
        return False, "Job title not identified"
    role_text = f"Job Title: {title}\n{text}"
    if not role_matches(role_text, target_role):
        return False, "Job title does not match target role family"

    lower = text.lower()
    if re.search(
        r"\b(?:not\s+for\s+indians?|no\s+indians?|indians?\s+not\s+eligible|"
        r"no\s+indian[- ]based\s+candidates?|india[- ]based\s+candidates?\s+not\s+accepted|"
        r"offshore\s+candidates?\s+not\s+accepted)\b", lower
    ):
        return False, "Post explicitly excludes Indian / offshore candidates"
    if any(str(item).lower() in lower for item in (extra_exclusions or [])):
        return False, "Excluded keyword found"
    if re.search(r"\b(?:local candidates only|locals only|must be local)\b", lower):
        return False, "Local-only restriction"

    explicit_types = extract_employment_types(text)
    structured_types = extract_employment_types(str(post.get("employment_types") or ""))
    employment_types = list(dict.fromkeys(explicit_types + structured_types))
    accepted_types = [item for item in employment_types if item in set(SUPPORTED_EMPLOYMENT_TYPES)]
    if not accepted_types:
        allowed = ", ".join(_employment_label(item) for item in SUPPORTED_EMPLOYMENT_TYPES)
        return False, f"No supported employment arrangement explicitly offered (accepted: {allowed})"

    location = str(post.get("location") or extract_job_location(text))
    if not is_us_location(location):
        return False, "US job location not established from the supplied post details"

    age = parse_age_hours(text, post.get("posted_age_hours"))
    if age is None:
        return False, "Posting age not established; supply posted_age_hours from the post"
    if age >= POST_MAX_AGE_HOURS or age < 0:
        return False, f"Post is outside the last {POST_MAX_AGE_HOURS} hours or age is ambiguous at the boundary"

    profile = candidate_profile or {}
    min_years = experience_years_required(text)
    if not profile.get("demo_only"):
        if re.search(r"\b(?:senior|sr\.?|staff|lead|principal|architect|director|manager)\b", title, re.I):
            return False, "Seniority does not match the junior / associate candidate profile"
        if min_years is not None and min_years >= 5:
            return False, f"Job requires {min_years}+ years; this profile is project-based / junior"
    else:
        demo_years = int(profile.get("demo_experience_years", 0) or 0)
        if min_years is not None and min_years > demo_years:
            return False, f"Demo profile has {demo_years} fictional years; job requires {min_years}+ years"
    return True, "Eligible"
