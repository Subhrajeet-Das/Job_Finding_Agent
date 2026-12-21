import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from modules.csv_import import import_recruiter_csv, CSV_HEADERS
from client_config import CLIENTS
from modules import csv_import

class CsvImportTests(unittest.TestCase):
    def make_csv(self, path: Path, rows: list[dict]):
        with path.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_HEADERS)
            writer.writeheader(); writer.writerows(rows)

    def test_csv_import_queues_publicly_sourced_email(self):
        row = {
            "recruiter_name": "Casey Recruiter", "recruiter_email": "casey@agency.com",
            "email_publicly_listed": "true", "email_source_url": "https://agency.com/contact",
            "company": "Example Analytics", "role": "Junior Python Developer",
            "location": "Dallas, TX, USA", "employment_types": "W2", "posted_age_hours": "2",
            "post_url": "https://www.linkedin.com/posts/example-post",
            "job_description": "Job Title: Junior Python Developer\nLocation: Dallas, TX, USA\nW2\nPython SQL\nPosted: 2h ago",
            "demo_only": "false",
        }
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "input.csv"; self.make_csv(path, [row])
            with patch("modules.manual_import.upsert_recruiters") as queue:
                result = import_recruiter_csv(CLIENTS["subhrajeet_das"], "Junior Python Developer", path)
        self.assertEqual(result["queued"], 1)
        queue.assert_called_once()

    def test_csv_import_routes_missing_contact_evidence_to_review(self):
        row = {
            "recruiter_name": "Casey Recruiter", "recruiter_email": "casey@agency.com",
            "email_publicly_listed": "false", "email_source_url": "",
            "company": "Example Analytics", "role": "Junior Python Developer",
            "location": "Dallas, TX, USA", "employment_types": "W2", "posted_age_hours": "2",
            "post_url": "https://www.linkedin.com/posts/example-post",
            "job_description": "Job Title: Junior Python Developer\nLocation: Dallas, TX, USA\nW2\nPython SQL\nPosted: 2h ago",
            "demo_only": "false",
        }
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "input.csv"; self.make_csv(path, [row])
            with patch("modules.manual_import.upsert_manual_review_posts") as review:
                result = import_recruiter_csv(CLIENTS["subhrajeet_das"], "Junior Python Developer", path)
        self.assertEqual(result["manual_review"], 1)
        review.assert_called_once()

    def test_header_template_is_created(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "imports" / "recruiters.csv"
            created = csv_import.ensure_import_template(path)
            self.assertTrue(created.is_file())
            with created.open(encoding="utf-8-sig") as f:
                self.assertEqual(next(csv.reader(f)), CSV_HEADERS)

if __name__ == "__main__":
    unittest.main()
