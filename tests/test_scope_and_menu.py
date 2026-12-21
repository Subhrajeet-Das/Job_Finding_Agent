import contextlib, io, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

import main
from modules import job_agent, search_links

CAND = {"name": "C", "verified_skills": ["Python", "SQL"], "location": "India"}
CFG = {"search_roles": ["Junior Python Developer", "Python Developer"], "search_terms": ["python developer"]}
OK = [
    {"id": 1, "position": "Junior Python Developer", "company": "IndiaCo", "location": "Bengaluru, India", "date": "2026-12-17T10:00:00Z", "url": "https://remoteok.com/1", "description": "Python SQL"},
    {"id": 2, "position": "Python Developer", "company": "GlobalCo", "location": "Remote, Worldwide", "date": "2026-12-17T10:00:00Z", "url": "https://remoteok.com/2", "description": "Python SQL"},
    {"id": 3, "position": "Junior Python Developer", "company": "StateCo", "location": "Remote, United States", "date": "2026-12-17T10:00:00Z", "url": "https://remoteok.com/3", "description": "Python SQL"},
]
ADZUNA = {"results": [{"id": "9", "title": "Python Developer", "company": {"display_name": "OfficeCo"}, "location": {"display_name": "Austin, TX"},
                       "redirect_url": "https://adzuna.com/9", "created": "2026-12-17T10:00:00Z", "description": "Python SQL on-site", "contract_time": "full_time"}]}


def run_search(**kw):
    with tempfile.TemporaryDirectory() as tmp:
        old = job_agent.JOBS_CSV, job_agent.CACHE_DIR
        job_agent.JOBS_CSV = Path(tmp) / "jobs.csv"; job_agent.CACHE_DIR = Path(tmp) / "c"; job_agent.CACHE_DIR.mkdir()
        def fake(source, url, **k):
            if source == "Remote OK": return OK, "x"
            if source.startswith("Adzuna"): return ADZUNA, "x"
            return {"jobs": []}, "x"
        try:
            with patch.object(job_agent, "_fetch_json", side_effect=fake), patch.dict("os.environ", {"ADZUNA_APP_ID": "a", "ADZUNA_APP_KEY": "b", "JOOBLE_API_KEY": ""}):
                return job_agent.discover_jobs(CAND, CFG, max_age_days=60, include_usajobs=False, **kw)
        finally:
            job_agent.JOBS_CSV, job_agent.CACHE_DIR = old


class ScopeTests(unittest.TestCase):
    def test_india_jobs_are_dropped_by_default_but_remote_stays(self):
        companies = {j["company"] for j in run_search(markets=("IN", "US"))["jobs"]}
        self.assertNotIn("IndiaCo", companies)
        self.assertTrue({"GlobalCo", "StateCo"} <= companies)

    def test_india_comes_back_when_switched_on(self):
        with patch.dict("os.environ", {"INCLUDE_INDIA_JOBS": "1"}):
            companies = {j["company"] for j in run_search(markets=("IN", "US"))["jobs"]}
        self.assertIn("IndiaCo", companies)

    def test_remote_only_drops_onsite_us_jobs(self):
        normal = {j["company"] for j in run_search(markets=("US",))["jobs"]}
        remote = {j["company"] for j in run_search(markets=("US",), remote_only=True)["jobs"]}
        self.assertIn("OfficeCo", normal); self.assertNotIn("OfficeCo", remote)
        self.assertTrue({"GlobalCo", "StateCo"} <= remote)

    def test_saved_india_rows_are_hidden_but_my_leads_stay(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = job_agent.JOBS_CSV; job_agent.JOBS_CSV = Path(tmp) / "jobs.csv"
            try:
                job_agent.add_manual_lead(CAND, title="Python Intern", company="Zed", email="hr@zed.io", location="Remote, India", text="python")
                import csv
                rows = job_agent._read_jobs()
                rows.append({**rows[0], "job_id": "india1", "source": "Himalayas", "title": "Java Dev", "market": "India", "public_contact_email": ""})
                job_agent._write_jobs(rows)
                self.assertEqual({r["job_id"] for r in job_agent.list_candidate_jobs("C")}, {rows[0]["job_id"]})
                self.assertEqual(len(job_agent._read_jobs()), 2)                       # nothing deleted
                with patch.dict("os.environ", {"INCLUDE_INDIA_JOBS": "1"}):
                    self.assertEqual(len(job_agent.list_candidate_jobs("C")), 2)
            finally:
                job_agent.JOBS_CSV = old


def keys(seq):
    return patch("builtins.input", side_effect=seq)


class MenuScopeTests(unittest.TestCase):
    def scope(self, answer, env=None):
        out = io.StringIO()
        with patch.dict("os.environ", env or {}), keys([answer]), contextlib.redirect_stdout(out):
            return main.select_search_scope(), out.getvalue()

    def test_default_scope_is_us_plus_remote(self):
        (result, text) = self.scope("")
        self.assertEqual(result, (("US",), False)); self.assertNotIn("India", text)

    def test_remote_only_scope(self):
        self.assertEqual(self.scope("2")[0], (("US",), True))
        self.assertIsNone(self.scope("9")[0])

    def test_old_market_menu_returns_when_india_enabled(self):
        (result, text) = self.scope("1", {"INCLUDE_INDIA_JOBS": "1"})
        self.assertEqual(result, (("IN",), False)); self.assertIn("India only", text)


class RemovedFeaturesTests(unittest.TestCase):
    def run_menu(self, seq):
        out = io.StringIO()
        with keys(seq), contextlib.redirect_stdout(out):
            main.main()
        return out.getvalue()

    def test_menu_text_and_name(self):
        text = self.run_menu(["13"])
        self.assertIn("JOB FINDING AGENT", text)
        for gone in ("analytics", "Synthetic", "Search sources", "INDIA + US", "India + US"):
            self.assertNotIn(gone, text)
        for kept in ("2. Job Finder", "7. Job-board links", "11. APPLY BY EMAIL", "13. Exit"):
            self.assertIn(kept, text)

    def test_removed_numbers_are_rejected_and_exit_still_16(self):
        text = self.run_menu(["14", "15", "16", "13"])
        self.assertEqual(text.count("Choose an option from 1 to 13."), 3); self.assertIn("Exiting.", text)

    def test_removed_functions_are_gone(self):
        for name in ("dashboard_menu", "synthetic_demo", "sources_history"):
            self.assertFalse(hasattr(main, name))


class RemoteLinkTests(unittest.TestCase):
    def test_remote_links(self):
        links = dict(search_links.job_board_links("python developer", ["US", "REMOTE"]))
        self.assertIn("LinkedIn jobs (Remote)", links)
        self.assertIn("f_WT=2", links["LinkedIn jobs (Remote)"])
        self.assertIn("l=Remote", links["Indeed (Remote)"])
        self.assertNotIn("Naukri (India)", links)

if __name__ == "__main__":
    unittest.main()
