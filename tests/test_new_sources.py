import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs

from modules import job_agent, search_links


JOOBLE = {"totalCount": 2, "jobs": [
    {"title": "Junior Python Developer", "location": "Bengaluru, Karnataka", "snippet": "Python SQL FastAPI", "source": "linkedin.com",
     "type": "Full-time", "link": "https://jooble.org/desc/111", "company": "Acme", "updated": "2026-12-18T10:00:00", "id": 1},
    {"title": "Python Developer", "location": "Paris, France", "snippet": "Python", "source": "x", "link": "https://jooble.org/desc/222",
     "company": "Foreign", "updated": "2026-12-18T10:00:00", "id": 2}]}
JSEARCH = {"data": [
    {"job_title": "Data Analyst", "employer_name": "Beta Inc", "job_city": "Hyderabad", "job_state": "Telangana", "job_country": "IN",
     "job_is_remote": False, "job_description": "SQL Power BI Python reporting", "job_apply_link": "https://www.linkedin.com/jobs/view/123",
     "job_publisher": "LinkedIn", "job_employment_type": "FULLTIME", "job_posted_at_datetime_utc": "2026-12-17T09:00:00.000Z"}]}
JOBICY = {"jobs": [
    {"id": 5, "url": "https://jobicy.com/jobs/5-python-dev", "jobTitle": "Python Developer", "companyName": "Remote Co",
     "jobGeo": "Anywhere", "jobType": ["Full-Time"], "jobLevel": "Junior", "jobDescription": "<p>Python and SQL</p>", "pubDate": "2026-12-18 08:00:00"}]}


class NormalizerTests(unittest.TestCase):
    def test_jooble_is_one_source_and_keeps_board_in_description(self):
        rows = job_agent._normalize_jooble(JOOBLE)
        self.assertEqual(rows[0]["source"], "Jooble"); self.assertEqual(rows[0]["company"], "Acme")
        self.assertTrue(rows[0]["description"].startswith("Listed via linkedin.com."))

    def test_jsearch_location_and_publisher(self):
        row = job_agent._normalize_jsearch(JSEARCH)[0]
        self.assertEqual(row["source"], "JSearch"); self.assertEqual(row["location"], "Hyderabad, Telangana, India")
        self.assertTrue(row["description"].startswith("Listed via LinkedIn."))
        self.assertTrue(job_agent.is_india_location(row["location"]))

    def test_jobicy_fields_and_html_stripped(self):
        row = job_agent._normalize_jobicy(JOBICY)[0]
        self.assertEqual((row["title"], row["company"], row["location"], row["employment_type"]), ("Python Developer", "Remote Co", "Anywhere", "Full-Time"))
        self.assertNotIn("<p>", row["description"])

    def test_bad_input_is_ignored(self):
        for fn in (job_agent._normalize_jooble, job_agent._normalize_jsearch, job_agent._normalize_jobicy):
            self.assertEqual(fn(None), []); self.assertEqual(fn({"jobs": ["x"], "data": ["x"]}), [])


class DiscoveryTests(unittest.TestCase):
    @patch.dict("os.environ", {"INCLUDE_INDIA_JOBS": "1"})
    def test_new_sources_flow_into_results_and_foreign_jobs_filtered(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = job_agent.JOBS_CSV, job_agent.CACHE_DIR
            job_agent.JOBS_CSV = Path(tmp) / "jobs.csv"; job_agent.CACHE_DIR = Path(tmp) / "c"; job_agent.CACHE_DIR.mkdir()
            calls = []
            def fake(source, url, **kw):
                calls.append((source, kw.get("method", "GET")))
                if source.startswith("Jooble"): return JOOBLE, "Jooble: test"
                if source.startswith("JSearch"): return JSEARCH, "JSearch: test"
                if source == "Jobicy": return JOBICY, "Jobicy: test"
                return {"jobs": []}, f"{source}: test"
            env = {"JOOBLE_API_KEY": "SECRETKEY1", "JSEARCH_API_KEY": "SECRETKEY2"}
            try:
                with patch.dict("os.environ", env), patch.object(job_agent, "_fetch_json", side_effect=fake):
                    result = job_agent.discover_jobs(
                        {"name": "C", "verified_skills": ["Python", "SQL", "Power BI"], "location": "India"},
                        {"search_roles": ["Junior Python Developer", "Python Developer", "Data Analyst"], "search_terms": ["python developer"]},
                        max_age_days=30, include_usajobs=False, markets=("IN",))
            finally:
                job_agent.JOBS_CSV, job_agent.CACHE_DIR = old
            sources = {r["source"] for r in result["jobs"]}
            self.assertTrue({"Jooble", "JSearch", "Jobicy"} <= sources)
            self.assertNotIn("Foreign", {r["company"] for r in result["jobs"]})
            self.assertTrue(any(c == ("Jooble-IN", "POST") for c in calls))

    def test_keys_never_appear_in_error_text(self):
        err = RuntimeError("403 Client Error for url: https://jooble.org/api/SECRETKEY1?app_key=ABC123&x=1")
        text = job_agent._safe_err(err, "SECRETKEY1")
        self.assertNotIn("SECRETKEY1", text); self.assertNotIn("ABC123", text)


class LinkTests(unittest.TestCase):
    def test_job_board_links(self):
        links = search_links.job_board_links("python developer", ["IN", "US"])
        labels = " | ".join(l for l, _ in links)
        for name in ("LinkedIn jobs", "LinkedIn hiring posts", "Indeed", "Naukri", "Foundit"):
            self.assertIn(name, labels)
        for _, url in links: self.assertTrue(url.startswith("https://"))
        li = next(u for l, u in links if l.startswith("LinkedIn jobs (India)"))
        q = parse_qs(urlsplit(li).query)
        self.assertEqual((q["keywords"][0], q["location"][0]), ("python developer", "India"))

    def test_us_only_has_no_indian_boards(self):
        labels = " ".join(l for l, _ in search_links.job_board_links("data analyst", ["US"]))
        self.assertNotIn("Naukri", labels)

    def test_recruiter_links(self):
        links = search_links.recruiter_links("PradeepIT Consulting", "Java developer")
        self.assertEqual(len(links), 4)
        self.assertIn("/search/results/people/", links[0][1])
        with self.assertRaises(ValueError): search_links.recruiter_links("  ")

    def test_open_links_only_opens_https(self):
        with patch.object(search_links.webbrowser, "open_new_tab", return_value=True) as w:
            n = search_links.open_links(["https://a.com", "http://b.com", "javascript:alert(1)"])
        self.assertEqual(n, 1); w.assert_called_once_with("https://a.com")

if __name__ == "__main__":
    unittest.main()


class MenuTests(unittest.TestCase):
    """Drives the real menu with scripted input (no network, no email)."""
    def run_menu(self, keys):
        import io, contextlib, os, tempfile, csv
        import main
        from modules import email_apply as ea
        with tempfile.TemporaryDirectory() as tmp:
            jobs = Path(tmp) / "jobs.csv"
            row = dict(job_id="p1", candidate="Subhrajeet Das", title="Java full stack developer", company="Pradeep", market="Worldwide remote", location="Remote, Worldwide",
                       source="Himalayas", match_score="71", status="APPROVED_TO_APPLY", age_days="3", application_url="https://h.app/x",
                       description="Java Spring Boot React TypeScript microservices", public_contact_email="hr@pradeep-example.com", contact_evidence="in post")
            with jobs.open("w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=job_agent.FIELDS, restval=""); w.writeheader(); w.writerow(row)
            sent = []
            env = {"GMAIL_EMAIL": "me@gmail.com", "GMAIL_APP_PASSWORD": "abcdefghijklmnop", "GEMINI_API_KEY": "", "EMAIL_DELAY_SECONDS": "0"}
            out = io.StringIO()
            with patch.object(job_agent, "JOBS_CSV", jobs), patch.dict("os.environ", env), \
                 patch.object(ea, "smtp_send_message", side_effect=lambda m, u, p, r: sent.append(r)), \
                 patch.object(ea, "candidate_already_contacted", return_value=False), patch.object(ea, "sent_today", return_value=0), \
                 patch.object(ea, "record_sent"), patch.object(ea, "EMAIL_DELAY_SECONDS", 0), \
                 patch.object(search_links.webbrowser, "open_new_tab", return_value=True) as browser, \
                 patch("builtins.input", side_effect=keys), contextlib.redirect_stdout(out):
                main.main()
                self.last_rows = job_agent._read_jobs()
            return out.getvalue(), sent, browser

    def test_exit_is_16_and_9_is_not_exit(self):
        text, _, _ = self.run_menu(["9", "x", "16"])      # 9 opens the links menu, bad choice, then 16 exits
        self.assertIn("Exiting.", text); self.assertIn("13. Exit", text)

    def test_option_14_all_sends_to_approved_jobs(self):
        text, sent, _ = self.run_menu(["14", "1", "ALL", "SEND ALL", "16"])
        self.assertEqual(sent, [["hr@pradeep-example.com"]]); self.assertIn("SENT", text)

    def test_option_14_all_needs_confirmation(self):
        _, sent, _ = self.run_menu(["14", "1", "ALL", "no", "16"])
        self.assertEqual(sent, [])

    def test_recruiter_finder_opens_links(self):
        _, _, browser = self.run_menu(["9", "2", "1", "1", "1,2", "16"])
        self.assertEqual(browser.call_count, 2)


HN_THREAD = {"id": 1, "children": [
    {"id": 101, "created_at": "2026-12-03T10:00:00Z", "text": "Acme Labs | Junior Python Developer | REMOTE (worldwide) | Full-time<p>We build APIs with Python, FastAPI and PostgreSQL. Email your CV to <a href=\"mailto:jobs@acmelabs.dev\">jobs@acmelabs.dev</a> to apply."},
    {"id": 102, "created_at": "2026-12-03T10:05:00Z", "text": "BigCo | Senior Staff Engineer | Remote | US only<p>Python expert. Contact: hr@bigco.com"},
    {"id": 103, "created_at": "2026-12-03T10:06:00Z", "text": "NoEmail Inc | Python Developer | Remote (worldwide)<p>Apply on our website only."},
    {"id": 104, "created_at": "2026-12-03T10:07:00Z", "text": "Rustaceans | Backend Engineer | Remote (global)<p>Rust only. Email us: team@rustaceans.io"},
    {"id": 105, "created_at": "2026-12-03T10:08:00Z", "text": "Stateside | Data Analyst | Remote, US only | SQL, Power BI<p>Send your resume, email: people@stateside.com"},
]}


class HackerNewsTests(unittest.TestCase):
    CAND = {"name": "C", "verified_skills": ["Python", "SQL", "FastAPI", "Power BI fundamentals", "Git"]}

    def test_keeps_only_junior_relevant_posts_with_email(self):
        rows = job_agent._normalize_hn_hiring(HN_THREAD, self.CAND)
        by = {r["company"]: r for r in rows}
        self.assertEqual(set(by), {"Acme Labs", "Stateside"})            # senior, no-email, off-skill posts are dropped
        self.assertEqual(by["Acme Labs"]["title"], "Junior Python Developer")
        self.assertIn("Worldwide remote", by["Acme Labs"]["location"]); self.assertIn("US only", by["Stateside"]["location"])
        self.assertEqual(by["Acme Labs"]["source_url"], "https://news.ycombinator.com/item?id=101")
        _n, email, _e = job_agent._public_contact(by["Acme Labs"]["description"], "u")
        self.assertEqual(email, "jobs@acmelabs.dev")

    def test_hn_posts_reach_the_saved_list_with_their_email(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = job_agent.JOBS_CSV, job_agent.CACHE_DIR
            job_agent.JOBS_CSV = Path(tmp) / "jobs.csv"; job_agent.CACHE_DIR = Path(tmp) / "c"; job_agent.CACHE_DIR.mkdir()
            def fake(source, url, **kw):
                if source == "HN thread": return {"hits": [{"title": "Ask HN: Who is hiring? (December 2026)", "objectID": "999"}]}, "x"
                if source == "HN hiring": return HN_THREAD, "HN: test"
                return {"jobs": []}, f"{source}: test"
            try:
                with patch.dict("os.environ", {"JOOBLE_API_KEY": "", "JSEARCH_API_KEY": "", "RAPIDAPI_KEY": ""}), patch.object(job_agent, "_fetch_json", side_effect=fake):
                    cfg = {"search_roles": ["Junior Data Analyst"], "search_terms": ["data analyst"]}
                    r = job_agent.discover_jobs(self.CAND, cfg, max_age_days=60, include_usajobs=False, markets=("IN",))
                    r2 = job_agent.discover_jobs(self.CAND, cfg, max_age_days=60, include_usajobs=False, markets=("IN",))   # second run must keep them
                    kept = [x for x in job_agent.list_candidate_jobs("C")]
            finally:
                job_agent.JOBS_CSV, job_agent.CACHE_DIR = old
            self.assertEqual(sorted(j["company"] for j in r["jobs"] if j["source"] == "Hacker News"), ["Acme Labs", "Stateside"])
            self.assertEqual(r["with_email"], 2)
            self.assertEqual(sorted(j["public_contact_email"] for j in kept), ["jobs@acmelabs.dev", "people@stateside.com"])
            self.assertEqual(r2["updated"], 2)


class LeadAndFamilyTests(unittest.TestCase):
    def test_source_family(self):
        self.assertEqual(job_agent.source_family("Jooble · ceipal.com"), "Jooble")
        self.assertEqual(job_agent.source_family("Himalayas"), "Himalayas"); self.assertEqual(job_agent.source_family(""), "Unknown")

    def test_manual_lead_is_saved_with_email_and_survives_a_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = job_agent.JOBS_CSV; job_agent.JOBS_CSV = Path(tmp) / "jobs.csv"
            try:
                cand = {"name": "C", "verified_skills": ["Python", "SQL"]}
                row = job_agent.add_manual_lead(cand, title="Python Intern", company="Zed", email="HR@Zed.io",
                                                post_url="https://www.linkedin.com/posts/x", text="Python SQL intern", location="Remote, India")
                self.assertEqual(row["public_contact_email"], "hr@zed.io")
                saved = job_agent.list_candidate_jobs("C")
                self.assertEqual(len(saved), 1); self.assertEqual(saved[0]["source"], "My lead")
                with patch.object(job_agent, "_fetch_json", return_value=({"jobs": []}, "x")), patch.dict("os.environ", {"JOOBLE_API_KEY": ""}):
                    job_agent.discover_jobs(cand, {"search_roles": ["Junior Python Developer"], "search_terms": ["python"]}, include_usajobs=False, markets=("IN",))
                self.assertNotEqual(job_agent.list_candidate_jobs("C")[0]["status"], "FILTERED_OUT")
            finally:
                job_agent.JOBS_CSV = old


class LeadMenuTests(MenuTests):
    POST = ["Hiring: Junior Python Developer at Zed Labs (remote, India).", "Python, SQL, FastAPI. Send your CV to careers@zedlabs.io", "END"]

    def test_paste_a_hiring_post_saves_lead_with_email(self):
        text, sent, _ = self.run_menu(["9", "3", "1", *self.POST, "https://www.linkedin.com/posts/abc", "Junior Python Developer", "Zed Labs", "Remote, India", "n", "16"])
        self.assertIn("Found: careers@zedlabs.io", text); self.assertEqual(sent, [])
        lead = next(r for r in self.last_rows if r["source"] == "My lead")
        self.assertEqual((lead["public_contact_email"], lead["company"], lead["market"]), ("careers@zedlabs.io", "Zed Labs", "India"))
        self.assertIn("linkedin.com/posts/abc", lead["contact_evidence"])

    def test_paste_then_email_it_right_away(self):
        _, sent, _ = self.run_menu(["9", "3", "1", *self.POST, "", "Junior Python Developer", "Zed Labs", "Remote, India", "y", "SEND", "16"])
        self.assertEqual(sent, [["careers@zedlabs.io"]])
        self.assertEqual(next(r for r in self.last_rows if r["source"] == "My lead")["status"], "APPLIED_EMAIL")

    def test_paste_without_an_email_is_refused(self):
        text, _, _ = self.run_menu(["9", "3", "1", "Hiring a python developer, apply on our website please", "END", "16"])
        self.assertIn("No email address found", text)
        self.assertFalse(any(r["source"] == "My lead" for r in self.last_rows))

    def test_option_3_can_show_only_jobs_with_email(self):
        text, _, _ = self.run_menu(["3", "1", "y", "", "16"])
        self.assertIn("Saved job listings for Subhrajeet Das: 1", text); self.assertIn("✉", text)
