import unittest
from unittest.mock import patch
from modules.gmail_sender import send_outreach, is_demo_candidate, send_test_email_to_self
from modules.followup_sender import build_followup_message
from client_config import CLIENTS

class EmailWorkflowTests(unittest.TestCase):
    def recruiter(self):
        return {
            "lead_id": "lead-1",
            "recruiter_name": "Example Recruiter",
            "recruiter_email": "jobs@agency.com",
            "email_publicly_listed": "1",
            "email_source_url": "https://www.linkedin.com/posts/example-contact/",
            "role": "Python Developer",
            "post_url": "https://www.linkedin.com/feed/update/urn:li:activity:111/",
            "job_description": "Python Developer W2 Dallas TX",
            "approved": "1",
        }

    def test_real_profile_dry_run_does_not_send(self):
        ok, message = send_outreach(CLIENTS["subhrajeet_das"], self.recruiter(), dry_run=True)
        self.assertTrue(ok)
        self.assertIn("TEST PREVIEW", message)
        self.assertIn("jobs@agency.com", message)

    def test_demo_profile_blocked_from_live(self):
        ok, message = send_outreach(CLIENTS["demo_senior_python"], self.recruiter(), approved=True, dry_run=False)
        self.assertFalse(ok)
        self.assertIn("DEMO ONLY", message)

    def test_demo_lead_blocked_from_live(self):
        row = self.recruiter(); row["demo_only"] = "1"
        ok, message = send_outreach(CLIENTS["subhrajeet_das"], row, approved=True, dry_run=False)
        self.assertFalse(ok)
        self.assertIn("DEMO DATA", message)

    def test_real_profile_live_blocked_until_authorized(self):
        ok, message = send_outreach(CLIENTS["subhrajeet_das"], self.recruiter(), approved=True, dry_run=False)
        self.assertFalse(ok)
        self.assertIn("consent", message.lower())

    def test_live_send_requires_public_contact_evidence(self):
        row = self.recruiter(); row["email_source_url"] = ""; row["email_publicly_listed"] = "0"
        ok, message = send_outreach(CLIENTS["subhrajeet_das"], row, approved=True, dry_run=False)
        self.assertFalse(ok)
        self.assertIn("publicly listed", message)

    def test_live_outreach_refuses_missing_source_post_url(self):
        row = self.recruiter(); row["post_url"] = ""
        ok, message = send_outreach(CLIENTS["subhrajeet_das"], row, approved=True, dry_run=False)
        self.assertFalse(ok)
        self.assertIn("source post url", message.lower())

    def test_is_demo_candidate(self):
        self.assertTrue(is_demo_candidate(CLIENTS["demo_senior_python"]))
        self.assertFalse(is_demo_candidate(CLIENTS["subhrajeet_das"]))

    def test_test_email_to_self_uses_only_configured_sender(self):
        env = {"GMAIL_EMAIL": "owner@gmail.com", "GMAIL_APP_PASSWORD": "test-password"}
        with patch.dict("os.environ", env, clear=False), patch("modules.gmail_sender.smtp_send_message") as smtp, patch("modules.gmail_sender.record_sent") as save:
            ok, message = send_test_email_to_self()
        self.assertTrue(ok)
        self.assertIn("own inbox", message)
        smtp.assert_called_once()
        self.assertEqual(smtp.call_args.args[3], ["owner@gmail.com"])
        save.assert_called_once()
        self.assertEqual(save.call_args.args[0]["is_test"], "1")

    def test_followup_requires_original_message_id(self):
        with self.assertRaisesRegex(ValueError, "Message-ID"):
            build_followup_message({"recruiter_email":"jobs@agency.com"}, CLIENTS["subhrajeet_das"])

    def test_followup_headers_are_threaded(self):
        row = {"message_id": "<original@gmail.com>", "recruiter_email": "jobs@agency.com", "subject": "Python W2 role"}
        message = build_followup_message(row, CLIENTS["subhrajeet_das"])
        self.assertEqual(message["In-Reply-To"], row["message_id"])
        self.assertEqual(message["References"], row["message_id"])
        self.assertTrue(message["Subject"].startswith("Re:"))

    def test_followup_replies_to_latest_outbound_message_and_keeps_references(self):
        row = {
            "message_id": "<original@gmail.com>", "last_followup_message_id": "<followup1@gmail.com>",
            "references": "<original@gmail.com> <followup1@gmail.com>",
            "recruiter_email": "jobs@agency.com", "subject": "Python W2 role",
        }
        message = build_followup_message(row, CLIENTS["subhrajeet_das"])
        self.assertEqual(message["In-Reply-To"], "<followup1@gmail.com>")
        self.assertIn("<original@gmail.com>", message["References"])
        self.assertIn("<followup1@gmail.com>", message["References"])

if __name__ == "__main__":
    unittest.main()
