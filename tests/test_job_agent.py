import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modules import job_agent


class JobAgentTests(unittest.TestCase):
    def test_us_location_requires_positive_evidence(self):
        self.assertTrue(job_agent.is_us_location("Remote, USA"))
        self.assertTrue(job_agent.is_us_location("Austin, TX"))
        self.assertTrue(job_agent.is_us_location("New York, United States"))
        self.assertFalse(job_agent.is_us_location("Remote, Worldwide"))
        self.assertFalse(job_agent.is_us_location("Remote"))
        self.assertFalse(job_agent.is_us_location("Berlin, Germany"))

    def test_contact_email_requires_contact_context(self):
        name, email, evidence = job_agent._public_contact(
            "For applications, email your resume to jobs@example.com", "https://company.example/jobs/1")
        self.assertEqual(email, "jobs@example.com")
        self.assertIn("Source:", evidence)
        _, email2, _ = job_agent._public_contact("Footer: admin@example.com", "https://company.example/jobs/2")
        self.assertEqual(email2, "")

    def test_normalize_adzuna(self):
        rows = job_agent._normalize_adzuna({"results": [{
            "title": "Junior Python Developer", "company": {"display_name": "Example Co"},
            "location": {"display_name": "Austin, TX"}, "redirect_url": "https://adzuna.example/job/1",
            "contract_time": "full_time", "created": "2026-12-15T12:00:00Z", "description": "Python APIs"
        }]})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["company"], "Example Co")
        self.assertEqual(rows[0]["location"], "Austin, TX")

    def test_normalize_remotive(self):
        rows = job_agent._normalize_remotive({"jobs": [{
            "title": "Python Developer", "company_name": "Example Co",
            "candidate_required_location": "United States", "url": "https://remotive.com/jobs/1",
            "job_type": "full_time", "publication_date": "2026-12-10T10:00:00",
            "description": "Build Python APIs"
        }]})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["company"], "Example Co")
        self.assertEqual(rows[0]["employment_type"], "full_time")

    def test_india_location_and_market_matching(self):
        self.assertTrue(job_agent.is_india_location("Bhubaneswar, Odisha, India"))
        self.assertTrue(job_agent.is_india_location("Bengaluru, Karnataka"))
        self.assertFalse(job_agent.is_india_location("Austin, TX"))
        self.assertTrue(job_agent.market_matches_location("Bengaluru, India", ("IN",)))
        self.assertTrue(job_agent.market_matches_location("Remote, USA", ("US",)))
        self.assertTrue(job_agent.market_matches_location("Remote, Worldwide", ("IN", "US")))
        self.assertFalse(job_agent.market_matches_location("Berlin, Germany", ("IN", "US")))

    def test_strict_role_filter_rejects_senior_sales_analytics(self):
        role_cfg = {"search_roles": ["Junior Python Developer", "Data Analyst", "Power BI Analyst"]}
        self.assertTrue(job_agent._has_title_match("Junior Python Developer", role_cfg))
        self.assertTrue(job_agent._has_title_match("Data Analyst", role_cfg))
        self.assertFalse(job_agent._has_title_match("Sr. Director, Sales - Retail Analytics", role_cfg))
        self.assertFalse(job_agent._has_title_match("Senior Data Engineer", role_cfg))
        self.assertFalse(job_agent._has_title_match("Sr. Python Developer", role_cfg))
        self.assertFalse(job_agent._has_title_match("Python", role_cfg))

    def test_normalize_himalayas_country_restrictions(self):
        # Current feed returns country names; accept object-shaped records too for compatibility.
        rows = job_agent._normalize_himalayas({"jobs": [
            {
                "title": "Entry-level Python Developer", "companyName": "India Remote Co", "companySlug": "india-remote-co",
                "guid": "entry-python", "locationRestrictions": ["India"],
                "applicationLink": "https://example.com/apply", "pubDate": 1797500000,
                "description": "Python and FastAPI", "employmentType": "Full Time"
            },
            {
                "title": "Junior Data Analyst", "companyName": "Multi-market Co", "companySlug": "multi-market-co",
                "guid": "junior-data-analyst",
                "locationRestrictions": [{"alpha2": "IN", "name": "India", "slug": "india"},
                                         {"alpha2": "US", "name": "United States", "slug": "united-states"}],
                "applicationLink": "https://example.com/data-apply", "pubDate": 1797500000000,
                "description": "SQL, Power BI and reporting", "employmentType": "Full Time"
            },
            {
                "title": "Worldwide Python Developer", "companyName": "Global Co", "companySlug": "global-co",
                "guid": "worldwide-python", "locationRestrictions": [],
                "applicationLink": "https://example.com/global-apply", "pubDate": 1797500000,
                "description": "Python", "employmentType": "Contractor"
            },
        ]})
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["location"], "India")
        self.assertEqual(rows[0]["application_url"], "https://example.com/apply")
        self.assertEqual(rows[1]["location"], "India, United States")
        self.assertEqual(rows[2]["location"], "Worldwide remote")
        parsed_seconds = job_agent._parse_date(1797500000)
        parsed_millis = job_agent._parse_date(1797500000000)
        self.assertEqual(parsed_seconds, parsed_millis)

    @patch.dict("os.environ", {"INCLUDE_INDIA_JOBS": "1"})
    def test_discovery_filters_locations_and_irrelevant_roles(self):
        fake_ok = [
            {"id": 1, "position": "Junior Python Developer", "company": "India Co", "location": "Bengaluru, India", "date": "2026-12-17T10:00:00Z", "url": "https://remoteok.com/jobs/1", "description": "Python SQL FastAPI"},
            {"id": 2, "position": "Sr. Director, Sales - Retail Analytics", "company": "NielsenIQ", "location": "US Only", "date": "2026-12-17T10:00:00Z", "url": "https://remoteok.com/jobs/2", "description": "Retail analytics sales"},
            {"id": 3, "position": "Python Developer", "company": "Global Co", "location": "Remote, Worldwide", "date": "2026-12-17T10:00:00Z", "url": "https://remoteok.com/jobs/3", "description": "Python"},
        ]
        fake_remotive = {"jobs": []}
        fake_himalayas = {"jobs": []}
        with tempfile.TemporaryDirectory() as tmp:
            original_csv, original_cache = job_agent.JOBS_CSV, job_agent.CACHE_DIR
            job_agent.JOBS_CSV = Path(tmp) / "jobs.csv"
            job_agent.CACHE_DIR = Path(tmp) / "cache"
            job_agent.CACHE_DIR.mkdir()
            def fake_fetch(source, url, **kwargs):
                if source == "Remote OK": return fake_ok, "Remote OK: test"
                if source == "Remotive": return fake_remotive, "Remotive: test"
                return fake_himalayas, "Himalayas: test"
            with patch.object(job_agent, "_fetch_json", side_effect=fake_fetch):
                result = job_agent.discover_jobs(
                    {"name": "Candidate", "verified_skills": ["Python", "SQL", "FastAPI"], "location": "India"},
                    {"search_roles": ["Junior Python Developer", "Python Developer"], "search_terms": ["python developer"]},
                    max_age_days=30, include_usajobs=False, markets=("IN", "US"))
            self.assertEqual(result["matched"], 2)
            titles = {r["title"] for r in result["jobs"]}
            self.assertIn("Junior Python Developer", titles)
            self.assertIn("Python Developer", titles)
            self.assertNotIn("Sr. Director, Sales - Retail Analytics", titles)
            self.assertEqual(result["added"], 2)
            job_agent.JOBS_CSV, job_agent.CACHE_DIR = original_csv, original_cache

    def test_application_pack_uses_verified_candidate_details(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_root = job_agent.ROOT
            job_agent.ROOT = Path(tmp)
            try:
                path = job_agent.generate_application_pack(
                    {"title": "Junior Python Developer", "company": "Example Co", "source_url": "https://example.com/jobs/1"},
                    {"name": "Test Candidate", "location": "India", "email": "test@example.com", "verified_skills": ["Python", "SQL"]})
                content = path.read_text(encoding="utf-8")
                self.assertIn("project experience", content)
                self.assertIn("not been verified", content)
                self.assertIn("https://example.com/jobs/1", content)
            finally:
                job_agent.ROOT = old_root


if __name__ == "__main__":
    unittest.main()
