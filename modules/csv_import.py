"""Import user-curated recruiter posts from a CSV file."""
from __future__ import annotations
import csv
from pathlib import Path
from config import IMPORT_TEMPLATE_CSV, MAX_IMPORT_ROWS
from modules.manual_import import import_csv_row

CSV_HEADERS = [
    "recruiter_name", "recruiter_email", "email_publicly_listed", "email_source_url",
    "company", "role", "location", "employment_types", "posted_age_hours",
    "post_url", "job_description", "demo_only",
]


def ensure_import_template(path: Path | None = None) -> Path:
    target = path or IMPORT_TEMPLATE_CSV
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        with target.open("w", newline="", encoding="utf-8-sig") as stream:
            csv.DictWriter(stream, fieldnames=CSV_HEADERS).writeheader()
    return target


def import_recruiter_csv(candidate: dict, target_role: str, path: str | Path | None = None) -> dict:
    source = Path(path).expanduser() if path else ensure_import_template()
    if not source.is_file():
        raise FileNotFoundError(f"CSV import file not found: {source}")
    with source.open("r", newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames:
            raise ValueError("CSV file is empty or has no header row.")
        missing = [name for name in CSV_HEADERS if name not in reader.fieldnames]
        if missing:
            raise ValueError("CSV is missing required columns: " + ", ".join(missing))
        results = {"queued": 0, "manual_review": 0, "rejected": 0, "messages": []}
        for index, row in enumerate(reader, 1):
            if index > MAX_IMPORT_ROWS:
                results["messages"].append(f"Stopped at the configured limit of {MAX_IMPORT_ROWS} rows.")
                break
            if not any(str(v or "").strip() for v in row.values()):
                continue
            status, message = import_csv_row(row, candidate, target_role)
            results[status] = results.get(status, 0) + 1
            results["messages"].append(f"Row {index}: {status.upper()} — {message}")
    return results
