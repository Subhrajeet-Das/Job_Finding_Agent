import unittest
from unittest.mock import patch
from modules.manual_import import import_manual_post, suggest_emails_in_post
from client_config import CLIENTS

class ManualImportTests(unittest.TestCase):
    def base(self):
        text = "2h •\nJob Title: Python Developer\nLocation: Dallas, TX, USA\nW2 only\nPython FastAPI SQL"
        return text, "https://www.linkedin.com/feed/update/urn:li:activity:123/"

    def contact(self):
        return {
            "recruiter_email": "jobs@agency.com",
            "email_publicly_listed": True,
            "email_source_url": "https://www.linkedin.com/posts/recruiter-contact/",
        }

    def test_valid_manual_post_is_queued_only_with_public_contact_evidence(self):
        text, url = self.base()
        with patch("modules.manual_import.upsert_recruiters") as upsert:
            status, message = import_manual_post(text, url, CLIENTS["subhrajeet_das"], "Junior Python Developer", **self.contact())
        self.assertEqual(status, "queued", message)
        upsert.assert_called_once()
        self.assertEqual(upsert.call_args.args[0][0]["email_publicly_listed"], "1")

    def test_missing_email_goes_to_manual_review(self):
        text, url = self.base()
        with patch("modules.manual_import.upsert_manual_review_posts") as upsert:
            status, _ = import_manual_post(text, url, CLIENTS["subhrajeet_das"], "Junior Python Developer")
        self.assertEqual(status, "manual_review")
        upsert.assert_called_once()

    def test_email_without_public_source_goes_to_manual_review(self):
        text, url = self.base()
        with patch("modules.manual_import.upsert_manual_review_posts") as upsert:
            status, _ = import_manual_post(text, url, CLIENTS["subhrajeet_das"], "Junior Python Developer", recruiter_email="jobs@agency.com", email_publicly_listed=True)
        self.assertEqual(status, "manual_review")
        upsert.assert_called_once()

    def test_email_suggestions_only_scan_user_pasted_text_and_exclude_placeholders(self):
        found = suggest_emails_in_post("Contact the recruiter at jobs@agency.com. Do not use no-reply@example.invalid")
        self.assertEqual(found, ["jobs@agency.com"])

    def test_email_in_candidate_text_is_not_automatically_extracted(self):
        text, url = self.base()
        text += "\nCandidate email: candidate@gmail.com"
        with patch("modules.manual_import.upsert_manual_review_posts") as upsert:
            status, _ = import_manual_post(text, url, CLIENTS["subhrajeet_das"], "Junior Python Developer")
        self.assertEqual(status, "manual_review")
        row = upsert.call_args.args[0][0]
        self.assertEqual(row["recruiter_email"], "")

    def test_manual_import_stores_actual_title_not_search_phrase(self):
        text, url = self.base()
        with patch("modules.manual_import.upsert_recruiters") as upsert:
            status, _ = import_manual_post(text, url, CLIENTS["subhrajeet_das"], "Junior Python Developer", **self.contact())
        self.assertEqual(status, "queued")
        self.assertEqual(upsert.call_args.args[0][0]["role"], "Python Developer")

    def test_w2_only_manual_post_is_queued_and_tagged(self):
        text, url = self.base()
        with patch("modules.manual_import.upsert_recruiters") as upsert:
            status, _ = import_manual_post(text, url, CLIENTS["subhrajeet_das"], "Junior Python Developer", **self.contact())
        self.assertEqual(status, "queued")
        self.assertEqual(upsert.call_args.args[0][0]["employment_types"], "W2")

if __name__ == "__main__":
    unittest.main()
