import tempfile
import csv
import unittest
from pathlib import Path
from unittest.mock import patch
from modules import storage

class StorageTests(unittest.TestCase):
    def test_manual_review_schema_exists(self):
        self.assertTrue(hasattr(storage, "MANUAL_REVIEW_CSV"))
        self.assertIn("email_source_url", storage.MANUAL_REVIEW_FIELDS)
        self.assertIn("status", storage.MANUAL_REVIEW_FIELDS)

    def test_manual_review_upsert_and_dedup(self):
        row = {"lead_id": "abc123", "post_url": "", "candidate": "Subhrajeet Das", "status": "needs_source_url", "note": "No URL"}
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "manual.csv"
            with patch.object(storage, "MANUAL_REVIEW_CSV", target):
                first = storage.upsert_manual_review_posts([row])
                second = storage.upsert_manual_review_posts([{**row, "note": "updated"}])
                saved = storage.load_manual_review_posts()
        self.assertEqual(first, 1)
        self.assertEqual(second, 0)
        self.assertEqual(saved[0]["note"], "updated")

    def test_recruiter_upsert_requires_public_email_evidence(self):
        row = {
            "lead_id": "id1", "post_url": "https://www.linkedin.com/posts/post1/",
            "candidate": "C", "recruiter_email": "x@y.com", "email_publicly_listed": "1",
            "email_source_url": "https://www.linkedin.com/posts/contact/", "role": "Python Developer",
        }
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "r.csv"
            with patch.object(storage, "RECRUITERS_CSV", target):
                self.assertEqual(storage.upsert_recruiters([row]), 1)
                self.assertEqual(storage.upsert_recruiters([row]), 0)
                self.assertEqual(len(storage.load_recruiters()), 1)

    def test_recruiter_upsert_rejects_missing_public_evidence(self):
        row = {"lead_id": "id1", "post_url": "https://www.linkedin.com/posts/post1/", "candidate": "C", "recruiter_email": "x@y.com"}
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "r.csv"
            with patch.object(storage, "RECRUITERS_CSV", target):
                self.assertEqual(storage.upsert_recruiters([row]), 0)

    def test_legacy_manual_review_csv_is_upgraded_without_losing_rows(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "legacy_manual.csv"
            target.write_text(
                "post_key,recruiter_email,role,candidate,status\n"
                "key123,public@agency.com,Python Developer,Subhrajeet Das,needs_source_url\n",
                encoding="utf-8",
            )
            rows = storage.read_rows(target, storage.MANUAL_REVIEW_FIELDS)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["recruiter_email"], "public@agency.com")
            self.assertEqual(rows[0]["employment_types"], "")
            with target.open("r", newline="", encoding="utf-8-sig") as stream:
                self.assertEqual(next(csv.reader(stream)), storage.MANUAL_REVIEW_FIELDS)

if __name__ == "__main__":
    unittest.main()
