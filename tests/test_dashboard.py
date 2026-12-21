import csv, json, tempfile, threading, unittest, urllib.request, urllib.error
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import dashboard_server as ds
from modules import job_agent


def _jobs(path):
    rows = [
        dict(job_id="a1", title="Python Developer", company="Acme", market="Worldwide remote", location="Remote, Worldwide", source="Himalayas",
             match_score="82", status="NEW", description="<script>alert(1)</script> Python", public_contact_email="hr@acme.com",
             contact_evidence="published in post", age_days="2", notes=""),
        dict(job_id="b2", title="Data Analyst", company="Beta", market="United States", location="NY", source="Jooble · ceipal.com",
             match_score="64", status="APPLIED_EMAIL", description="SQL", public_contact_email="", age_days="5", notes=""),
        dict(job_id="z9", title="Java Dev India", company="Delta", market="India", location="Pune, India", source="Himalayas",
             match_score="90", status="NEW", description="Java", public_contact_email="hr@delta.in", age_days="1", notes=""),
        dict(job_id="c3", title="Java Dev", company="Gamma", market="United States", location="Austin, TX", source="Jooble · waitwhat.com",
             match_score="71", status="APPROVED_TO_APPLY", description="Java", public_contact_email="jobs@gamma.com", age_days="1", notes=""),
    ]
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=job_agent.FIELDS, extrasaction="ignore", restval="")
        w.writeheader(); w.writerows(rows)


def _history(path):
    old = (datetime.now() - timedelta(days=9)).isoformat(timespec="seconds")
    rows = [dict(recruiter_email="x@y.com", role="Dev", subject="S", email_sent_status="sent", timestamp=old, followup_count="0", replied="0", candidate="Me", resume_path="C:/cv/My_CV.pdf"),
            dict(recruiter_email="t@y.com", role="Dev", subject="T", email_sent_status="sent", timestamp=old, is_test="1", candidate="Me")]
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["recruiter_email", "role", "subject", "email_sent_status", "timestamp", "followup_count", "replied", "candidate", "resume_path", "is_test"], restval="")
        w.writeheader(); w.writerows(rows)


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.jobs, self.hist = d / "jobs.csv", d / "hist.csv"
        _jobs(self.jobs); _history(self.hist)
        self.patches = [patch.object(ds, "JOBS", self.jobs), patch.object(ds, "HISTORY", self.hist),
                        patch.object(job_agent, "JOBS_CSV", self.jobs),
                        patch.dict("os.environ", {"GMAIL_EMAIL": "a@gmail.com", "GMAIL_APP_PASSWORD": "x" * 16})]
        for p in self.patches: p.start()
        self.srv = ds.ThreadingHTTPServer(("127.0.0.1", 0), ds.Handler)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown(); self.srv.server_close()
        for p in self.patches: p.stop()
        self.tmp.cleanup()

    def req(self, path, data=None, headers=None):
        h = {"Host": f"127.0.0.1:{self.port}"}; h.update(headers or {})
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=json.dumps(data).encode() if data is not None else None, headers=h, method="POST" if data is not None else "GET")
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, resp.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def test_snapshot_counts_emailed_as_applied_and_ignores_test_mail(self):
        k = json.loads(self.req("/api/status")[1])["kpi"]
        self.assertEqual((k["total"], k["new"], k["approved"], k["applied"]), (3, 1, 1, 1))
        self.assertEqual((k["sent_total"], k["awaiting"], k["followups_due"]), (1, 1, 1))
        self.assertEqual(k["with_email"], 2)

    def test_no_next_actions_panel_data_and_sources_merged(self):
        d = json.loads(self.req("/api/status")[1])
        self.assertNotIn("actions", d)
        self.assertEqual(d["sources"], {"Himalayas": 1, "Jooble": 2})          # Jooble is ONE source, not one per board
        self.assertEqual({j["source"] for j in d["jobs"]}, {"Himalayas", "Jooble"})
        self.assertEqual(d["sent"][0]["cv"], "My_CV.pdf")

    def test_contact_links_and_role_searches_present(self):
        d = json.loads(self.req("/api/status")[1])
        job = next(j for j in d["jobs"] if j["job_id"] == "a1")
        self.assertEqual(len(job["contact_links"]), 4)
        self.assertTrue(all(l["url"].startswith("https://") for l in job["contact_links"]))
        self.assertTrue(any("linkedin.com/search/results/people" in l["url"] for l in job["contact_links"]))
        self.assertTrue(d["searches"] and all(x["links"] for x in d["searches"]))

    def test_status_update_needs_token_and_valid_status(self):
        tok = json.loads(self.req("/api/status")[1])["token"]
        self.assertEqual(self.req("/api/update", {"job_id": "a1", "status": "SKIPPED"})[0], 403)
        self.assertEqual(self.req("/api/update", {"job_id": "a1", "status": "SKIPPED"}, {"X-Dashboard-Token": "wrong"})[0], 403)
        self.assertEqual(self.req("/api/update", {"job_id": "a1", "status": "HACKED"}, {"X-Dashboard-Token": tok})[0], 400)
        self.assertEqual(self.req("/api/update", {"job_id": "nope", "status": "SKIPPED"}, {"X-Dashboard-Token": tok})[0], 400)
        code, body = self.req("/api/update", {"job_id": "a1", "status": "APPROVED_TO_APPLY", "notes": "call Monday"}, {"X-Dashboard-Token": tok})
        self.assertEqual(code, 200, body)
        row = next(r for r in job_agent._read_jobs() if r["job_id"] == "a1")
        self.assertEqual((row["status"], row["notes"]), ("APPROVED_TO_APPLY", "call Monday"))

    def test_blocks_foreign_origin_and_host(self):
        tok = json.loads(self.req("/api/status")[1])["token"]
        self.assertEqual(self.req("/api/update", {"job_id": "a1", "status": "SKIPPED"}, {"X-Dashboard-Token": tok, "Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.req("/api/status", headers={"Host": "evil.example"})[0], 403)

    def test_page_served(self):
        code, body = self.req("/")
        self.assertEqual(code, 200); self.assertIn("Ready to email", body); self.assertNotIn("What to do next", body)

if __name__ == "__main__":
    unittest.main()


class IndiaHiddenTests(DashboardTests):
    def test_india_jobs_are_hidden_not_deleted_and_can_be_switched_on(self):
        d = json.loads(self.req("/api/status")[1])
        self.assertNotIn("z9", {j["job_id"] for j in d["jobs"]})
        self.assertEqual(d["kpi"]["total"], 3)
        self.assertTrue(any(r["job_id"] == "z9" for r in job_agent._read_jobs()))       # still saved on disk
        with patch.dict("os.environ", {"INCLUDE_INDIA_JOBS": "1"}):
            d2 = json.loads(self.req("/api/status")[1])
        self.assertIn("z9", {j["job_id"] for j in d2["jobs"]})
