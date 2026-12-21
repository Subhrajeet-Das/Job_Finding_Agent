import unittest
from pathlib import Path
from unittest.mock import patch
from client_config import CLIENTS
from modules import email_apply as ea


def job(**kw):
    base = {"job_id": "j1", "title": "Junior Data Analyst", "company": "Acme", "source": "Remotive",
            "source_url": "https://example.com/job/1", "market": "IN",
            "description": "Data Analyst. Python, SQL, Power BI and Pandas required. Contact: hr@acme.com",
            "public_contact_email": "hr@acme.com", "contact_evidence": "email hr@acme.com", "status": "NEW"}
    base.update(kw); return base


class EmailApplyTests(unittest.TestCase):
    def setUp(self): self.c = CLIENTS["subhrajeet_das"]

    def test_role_groups(self):
        self.assertEqual(ea.role_group_for_title("Power BI Developer"), "2")
        self.assertEqual(ea.role_group_for_title("Junior Python Developer"), "1")
        self.assertEqual(ea.role_group_for_title("Spring Boot Developer"), "3")

    def test_preview_attaches_cv_and_never_sends(self):
        prepared = ea.prepare_attachment(self.c, job())
        with patch.object(ea, "smtp_send_message") as smtp, patch.object(ea, "candidate_already_contacted", return_value=False):
            ok, text = ea.send_application(self.c, job(), prepared, dry_run=True)
        self.assertTrue(ok); smtp.assert_not_called()
        self.assertIn("ATTACHMENT:", text); self.assertIn("Junior Data Analyst", text)
        self.assertNotIn("work authorization", text.lower())

    def test_blocks_missing_email_demo_and_duplicates(self):
        self.assertIsNotNone(ea.check_ready(self.c, job(public_contact_email="")))
        self.assertIsNotNone(ea.check_ready(CLIENTS["demo_senior_python"], job()))
        with patch.object(ea, "candidate_already_contacted", return_value=True):
            self.assertIn("already", ea.check_ready(self.c, job()))

    def test_live_send_uses_smtp_once_and_records(self):
        prepared = ea.prepare_attachment(self.c, job())
        env = {"GMAIL_EMAIL": "me@gmail.com", "GMAIL_APP_PASSWORD": "abcd efgh ijkl mnop"}
        with patch.dict("os.environ", env), patch.object(ea, "smtp_send_message") as smtp, \
             patch.object(ea, "candidate_already_contacted", return_value=False), \
             patch.object(ea, "sent_today", return_value=0), patch.object(ea, "record_sent") as rec, \
             patch.object(ea, "update_job") as upd, patch.object(ea, "EMAIL_DELAY_SECONDS", 0):
            ok, _ = ea.send_application(self.c, job(), prepared, dry_run=False)
        self.assertTrue(ok); smtp.assert_called_once(); rec.assert_called_once(); upd.assert_called_once()
        sent = smtp.call_args[0][0]
        self.assertEqual(len(list(sent.iter_attachments())), 1)

if __name__ == "__main__":
    unittest.main()


class ManualAndAiTests(unittest.TestCase):
    def setUp(self): self.c = CLIENTS["subhrajeet_das"]

    def test_manual_job_is_sendable_and_attaches_cv(self):
        j = ea.manual_job(self.c, to_email="hr@startup.io", title="Junior Python Developer", company="Startup",
                          description="Python FastAPI SQL developer needed for backend APIs.")
        with patch.object(ea, "candidate_already_contacted", return_value=False):
            self.assertIsNone(ea.check_ready(self.c, j))
        prepared = ea.prepare_attachment(self.c, j)
        with patch.object(ea, "candidate_already_contacted", return_value=False):
            ok, text = ea.send_application(self.c, j, prepared, dry_run=True)
        self.assertTrue(ok); self.assertIn("hr@startup.io", text); self.assertIn("ATTACHMENT:", text)

    def test_ai_body_rejects_unsafe_or_missing(self):
        with patch.dict("os.environ", {"GEMINI_API_KEY": ""}):
            self.assertIsNone(ea.ai_body(self.c, job(), ["Python"]))
        bad = {"candidates": [{"content": {"parts": [{"text": "I am authorized to work in the US. " * 6}]}}]}
        import json, io
        class R(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): pass
        with patch.dict("os.environ", {"GEMINI_API_KEY": "x"}), patch.object(ea.urllib.request, "urlopen", return_value=R(json.dumps(bad).encode())):
            self.assertIsNone(ea.ai_body(self.c, job(), ["Python"]))

    def test_ai_body_accepted_and_used(self):
        good_text = ("My project work in Python, SQL and Pandas lines up with the data analysis duties in this role, "
                     "and I enjoy turning raw data into clear reports that teams can act on every week.")
        import json, io
        resp = {"candidates": [{"content": {"parts": [{"text": good_text}]}}]}
        class R(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): pass
        with patch.dict("os.environ", {"GEMINI_API_KEY": "x"}), patch.object(ea.urllib.request, "urlopen", return_value=R(json.dumps(resp).encode())):
            text = ea.ai_body(self.c, job(), ["Python"])
        self.assertEqual(text, good_text)
        self.assertIn(good_text, ea.build_body(self.c, job(), ["Python"], text))


class FixesTests(unittest.TestCase):
    def setUp(self): self.c = CLIENTS["subhrajeet_das"]

    def test_placeholder_recruiter_name_not_used(self):
        body = ea.build_body(self.c, job(recruiter_name="Not identified"), ["Python"])
        self.assertTrue(body.startswith("Dear Hiring Team,"))
        self.assertTrue(ea.build_body(self.c, job(recruiter_name="Priya"), ["Python"]).startswith("Dear Priya,"))

    def test_ai_text_with_leaked_instructions_is_rejected(self):
        import json, io
        class R(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): pass
        for bad in ("I am writing to express my strong interest in this role and my project work in Python and SQL fits well. " * 2,
                    "My verified skills in Python, SQL and Pandas match the reporting work in this role, without claiming any employment duration. " * 2):
            resp = {"candidates": [{"content": {"parts": [{"text": bad}]}}]}
            with patch.dict("os.environ", {"GEMINI_API_KEY": "x"}), patch.object(ea.urllib.request, "urlopen", return_value=R(json.dumps(resp).encode())):
                self.assertIsNone(ea.ai_body(self.c, job(), ["Python"]))

    def test_self_addressed_send_recorded_as_test_and_job_not_marked_applied(self):
        j = ea.manual_job(self.c, to_email="me@gmail.com", title="Test", description="Python developer role with SQL and APIs.")
        prepared = ea.prepare_attachment(self.c, j)
        env = {"GMAIL_EMAIL": "me@gmail.com", "GMAIL_APP_PASSWORD": "abcdefghijklmnop"}
        with patch.dict("os.environ", env), patch.object(ea, "smtp_send_message"), \
             patch.object(ea, "candidate_already_contacted", return_value=False), patch.object(ea, "sent_today", return_value=0), \
             patch.object(ea, "record_sent") as rec, patch.object(ea, "update_job") as upd, patch.object(ea, "EMAIL_DELAY_SECONDS", 0):
            ok, _ = ea.send_application(self.c, j, prepared, dry_run=False)
        self.assertTrue(ok); self.assertEqual(rec.call_args[0][0]["is_test"], "1"); upd.assert_not_called()


class HimalayasUrlTests(unittest.TestCase):
    def test_guid_url_not_doubled(self):
        from modules import job_agent
        src = Path(job_agent.__file__).read_text()
        self.assertIn('slug.lower().startswith("https://himalayas.app/")', src)


class NoDescriptionTests(unittest.TestCase):
    def setUp(self): self.c = CLIENTS["subhrajeet_das"]

    def test_skills_taken_from_title(self):
        self.assertEqual(ea.skills_from_title(self.c, "java dev"), ["Java"])
        self.assertIn("Spring Boot", ea.skills_from_title(self.c, "Java Spring Boot Developer"))
        self.assertEqual(ea.skills_from_title(self.c, "Sales Manager"), [])

    def test_no_ai_without_job_description(self):
        j = ea.manual_job(self.c, to_email="hr@x.com", title="java dev")
        with patch.object(ea, "ai_body") as ai:
            p = ea.prepare_attachment(self.c, j)
        ai.assert_not_called(); self.assertIsNone(p["ai_text"]); self.assertEqual(p["matched_skills"], ["Java"])
