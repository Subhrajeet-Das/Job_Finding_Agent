import unittest
from urllib.parse import urlsplit, parse_qs
from modules.linkedin_search import build_content_search_url

class LinkedInSearchTests(unittest.TestCase):
    def test_builds_content_search_url(self):
        url = build_content_search_url('"Junior Python Developer" recruiter USA')
        parsed = urlsplit(url)
        self.assertEqual(parsed.netloc, "www.linkedin.com")
        self.assertEqual(parsed.path, "/search/results/content/")
        self.assertIn("Junior Python Developer", parse_qs(parsed.query)["keywords"][0])

    def test_empty_query_is_rejected(self):
        with self.assertRaises(ValueError):
            build_content_search_url("  ")

if __name__ == "__main__":
    unittest.main()
