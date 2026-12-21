"""Central paths and settings for the Job Finding Agent."""
from pathlib import Path
import os
import re

try:
    from modules.env_loader import load_env
    load_env()
except Exception:
    pass

ROOT = Path(__file__).resolve().parent
DATABASE_DIR = ROOT / "database"
OUTPUT_DIR = ROOT / "output"
RESUME_OUTPUT_DIR = OUTPUT_DIR / "customized_resumes"
REPORT_OUTPUT_DIR = OUTPUT_DIR / "reports"
IMPORT_DIR = ROOT / "imports"
SAMPLE_DATA_DIR = ROOT / "sample_data"

RECRUITERS_CSV = DATABASE_DIR / "recruiters.csv"
MANUAL_REVIEW_CSV = DATABASE_DIR / "manual_review_posts.csv"
HISTORY_CSV = DATABASE_DIR / "email_sent_history.csv"
IMPORT_TEMPLATE_CSV = IMPORT_DIR / "recruiter_posts.csv"

for folder in (DATABASE_DIR, OUTPUT_DIR, RESUME_OUTPUT_DIR, REPORT_OUTPUT_DIR, IMPORT_DIR, SAMPLE_DATA_DIR):
    folder.mkdir(parents=True, exist_ok=True)

LINKEDIN_BASE = "https://www.linkedin.com"
POST_MAX_AGE_HOURS = int(os.getenv("POST_MAX_AGE_HOURS", "24"))
DAILY_SEND_LIMIT = int(os.getenv("DAILY_SEND_LIMIT", "10"))
FOLLOWUP_AFTER_DAYS = int(os.getenv("FOLLOWUP_AFTER_DAYS", "7"))
MAX_FOLLOWUPS = int(os.getenv("MAX_FOLLOWUPS", "1"))
EMAIL_DELAY_SECONDS = float(os.getenv("EMAIL_DELAY_SECONDS", "2"))
MAX_IMPORT_ROWS = int(os.getenv("MAX_IMPORT_ROWS", "500"))

DEFAULT_SUPPORTED_EMPLOYMENT_TYPES = ("C2C", "W2", "FULL_TIME", "CONTRACT")
_EMPLOYMENT_TYPE_ALIASES = {
    "C2C": "C2C", "W2": "W2", "W-2": "W2",
    "FULL_TIME": "FULL_TIME", "FULL-TIME": "FULL_TIME",
    "FULL TIME": "FULL_TIME", "FULLTIME": "FULL_TIME",
    "CONTRACT": "CONTRACT",
}


def parse_supported_employment_types(raw: str | None) -> tuple[str, ...]:
    if raw is None or not raw.strip():
        return DEFAULT_SUPPORTED_EMPLOYMENT_TYPES
    parsed = []
    for token in re.split(r"[,;|]", raw):
        normalized = re.sub(r"\s+", " ", token.strip().upper())
        value = _EMPLOYMENT_TYPE_ALIASES.get(normalized)
        if value and value not in parsed:
            parsed.append(value)
    return tuple(parsed) if parsed else DEFAULT_SUPPORTED_EMPLOYMENT_TYPES


SUPPORTED_EMPLOYMENT_TYPES = parse_supported_employment_types(os.getenv("ACCEPTED_EMPLOYMENT_TYPES"))


def india_jobs_enabled() -> bool:
    """India-located jobs are switched OFF by default (jobs stay saved, just hidden). INCLUDE_INDIA_JOBS=1 turns them back on."""
    return os.getenv("INCLUDE_INDIA_JOBS", "0").strip().lower() in {"1", "true", "yes", "on"}
